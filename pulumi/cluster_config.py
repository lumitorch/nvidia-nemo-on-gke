"""
NVIDIA NeMo on GKE - Cluster Configuration Stage
Configures Kueue, Filestore storage, multi-NIC networking, and TensorBoard
"""

import pulumi
import pulumi_gcp as gcp
import pulumi_kubernetes as k8s
from lumitorch_kueue_component import Kueue, KueueArgs

# Get configuration
config = pulumi.Config()
project_id = config.require("project_id")
gcp_config = pulumi.Config("gcp")
region = gcp_config.get("region") or "us-central1"

# Get cluster information from stack references or config
cluster_name = config.require("cluster_name")
cluster_location = config.require("cluster_location")

# Kueue configuration
kueue_version = config.get("kueue_version") or "v0.13.4"
gpu_flavor = config.get("gpu_flavor") or "a100"
total_gpus = config.require_int("total_gpus")

# Storage configuration
storage_tier = config.get("storage_tier") or "BASIC_HDD"
storage_size = config.get("storage_size") or "1Ti"

# Create Kubernetes provider for the cluster
k8s_provider = k8s.Provider(
    "gke-k8s",
    kubeconfig=pulumi.Output.all(cluster_name, cluster_location).apply(
        lambda args: f"""apiVersion: v1
clusters:
- cluster:
    server: https://{args[0]}
  name: {args[0]}
contexts:
- context:
    cluster: {args[0]}
    user: {args[0]}
  name: {args[0]}
current-context: {args[0]}
kind: Config
preferences: {{}}
users:
- name: {args[0]}
  user:
    exec:
      apiVersion: client.authentication.k8s.io/v1beta1
      command: gke-gcloud-auth-plugin
      installHint: Install gke-gcloud-auth-plugin for use with kubectl by following
        https://cloud.google.com/kubernetes-engine/docs/how-to/cluster-access-for-kubectl#install_plugin
      provideClusterInfo: true
"""
    ),
)

# Deploy Kueue using private registry component
kueue = Kueue(
    "kueue-system",
    KueueArgs(version=kueue_version, gpu_flavor=gpu_flavor, total_gpus=total_gpus),
    opts=pulumi.ResourceOptions(provider=k8s_provider),
)

# Create Filestore StorageClass
filestore_storage_class = k8s.storage.v1.StorageClass(
    "cluster-filestore-sc",
    metadata=k8s.meta.v1.ObjectMetaArgs(name="cluster-filestore"),
    provisioner="filestore.csi.storage.gke.io",
    volume_binding_mode="Immediate",
    allow_volume_expansion=True,
    parameters={"tier": storage_tier, "network": cluster_name},
    opts=pulumi.ResourceOptions(provider=k8s_provider),
)

# Create PersistentVolumeClaim for Filestore
filestore_pvc = k8s.core.v1.PersistentVolumeClaim(
    "cluster-filestore-pvc",
    metadata=k8s.meta.v1.ObjectMetaArgs(name="cluster-filestore", namespace="default"),
    spec=k8s.core.v1.PersistentVolumeClaimSpecArgs(
        access_modes=["ReadWriteMany"],
        storage_class_name="cluster-filestore",
        resources=k8s.core.v1.VolumeResourceRequirementsArgs(
            requests={"storage": storage_size}
        ),
    ),
    opts=pulumi.ResourceOptions(
        provider=k8s_provider, depends_on=[filestore_storage_class]
    ),
)

# Create multi-NIC network configurations for device mode
# These enable GPUDirect-TCPX for GPU-to-GPU communication
network_configs = []
for i in range(1, 5):  # vpc1 through vpc4
    # Network resource
    network = k8s.apiextensions.CustomResource(
        f"network-vpc{i}",
        api_version="networking.gke.io/v1",
        kind="Network",
        metadata=k8s.meta.v1.ObjectMetaArgs(name=f"vpc{i}"),
        spec={
            "parametersRef": {
                "group": "networking.gke.io",
                "kind": "GKENetworkParamSet",
                "name": f"vpc{i}",
            }
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )

    # GKENetworkParamSet resource
    gke_network_params = k8s.apiextensions.CustomResource(
        f"gke-network-params-vpc{i}",
        api_version="networking.gke.io/v1",
        kind="GKENetworkParamSet",
        metadata=k8s.meta.v1.ObjectMetaArgs(name=f"vpc{i}"),
        spec={
            "vpc": f"{cluster_name}-gpu-{i-1}",
            "vpcSubnet": f"{cluster_name}-gpu-{i-1}",
            "deviceMode": "NetDevice",
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )

    network_configs.append({"network": network, "params": gke_network_params})

# Create namespace for training workloads
train_namespace = k8s.core.v1.Namespace(
    "train-namespace",
    metadata=k8s.meta.v1.ObjectMetaArgs(name="train"),
    opts=pulumi.ResourceOptions(provider=k8s_provider),
)

# Configure Workload Identity for default service account
# This allows pods to access GCP services
default_sa_annotation = k8s.core.v1.ServiceAccount(
    "default-sa-annotation",
    metadata=k8s.meta.v1.ObjectMetaArgs(
        name="default",
        namespace="default",
        annotations={
            "iam.gke.io/gcp-service-account": pulumi.Output.concat(
                project_id, ".svc.id.goog[default/default]"
            )
        },
    ),
    opts=pulumi.ResourceOptions(provider=k8s_provider),
)

# Grant Workload Identity User role to default service account
default_compute_sa = gcp.compute.get_default_service_account(project=project_id)

workload_identity_binding = gcp.serviceaccount.IAMBinding(
    "default-sa-workload-identity",
    service_account_id=default_compute_sa.name,
    role="roles/iam.workloadIdentityUser",
    members=[
        pulumi.Output.concat(
            "serviceAccount:", project_id, ".svc.id.goog[default/default]"
        )
    ],
)

# Deploy TensorBoard
# ConfigMap for inverse proxy configuration
inverse_proxy_config = k8s.core.v1.ConfigMap(
    "inverse-proxy-config",
    metadata=k8s.meta.v1.ObjectMetaArgs(
        name="inverse-proxy-config", namespace="default"
    ),
    data={
        "Hostname": "http://tensorboard:6006",
    },
    opts=pulumi.ResourceOptions(provider=k8s_provider),
)

# TensorBoard Deployment
tensorboard_deployment = k8s.apps.v1.Deployment(
    "tensorboard",
    metadata=k8s.meta.v1.ObjectMetaArgs(name="tensorboard", namespace="default"),
    spec=k8s.apps.v1.DeploymentSpecArgs(
        replicas=1,
        selector=k8s.meta.v1.LabelSelectorArgs(match_labels={"app": "tensorboard"}),
        template=k8s.core.v1.PodTemplateSpecArgs(
            metadata=k8s.meta.v1.ObjectMetaArgs(labels={"app": "tensorboard"}),
            spec=k8s.core.v1.PodSpecArgs(
                containers=[
                    k8s.core.v1.ContainerArgs(
                        name="tensorboard",
                        image="tensorflow/tensorflow:latest",
                        command=["tensorboard"],
                        args=[
                            "--logdir=/logs",
                            "--host=0.0.0.0",
                            "--port=6006",
                        ],
                        ports=[
                            k8s.core.v1.ContainerPortArgs(
                                container_port=6006, name="http"
                            )
                        ],
                        volume_mounts=[
                            k8s.core.v1.VolumeMountArgs(
                                name="filestore", mount_path="/logs"
                            )
                        ],
                    )
                ],
                volumes=[
                    k8s.core.v1.VolumeArgs(
                        name="filestore",
                        persistent_volume_claim=k8s.core.v1.PersistentVolumeClaimVolumeSourceArgs(
                            claim_name="cluster-filestore"
                        ),
                    )
                ],
            ),
        ),
    ),
    opts=pulumi.ResourceOptions(provider=k8s_provider, depends_on=[filestore_pvc]),
)

# TensorBoard Service
tensorboard_service = k8s.core.v1.Service(
    "tensorboard-service",
    metadata=k8s.meta.v1.ObjectMetaArgs(name="tensorboard", namespace="default"),
    spec=k8s.core.v1.ServiceSpecArgs(
        selector={"app": "tensorboard"},
        ports=[k8s.core.v1.ServicePortArgs(port=6006, target_port=6006, name="http")],
        type="ClusterIP",
    ),
    opts=pulumi.ResourceOptions(provider=k8s_provider),
)

# Export outputs
pulumi.export("kueue_version", kueue_version)
pulumi.export("filestore_pvc_name", filestore_pvc.metadata.name)
pulumi.export("tensorboard_service", tensorboard_service.metadata.name)
pulumi.export("train_namespace", train_namespace.metadata.name)
pulumi.export("network_configs_count", len(network_configs))
