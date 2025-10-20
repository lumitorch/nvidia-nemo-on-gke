"""
NVIDIA NeMo on GKE - Training Deployment Stage
Deploys NeMo training jobs using Helm
"""

import time

import pulumi
import pulumi_kubernetes as k8s
from pulumi_kubernetes.helm.v3 import Chart, ChartOpts

# Get configuration
config = pulumi.Config()
project_id = config.require("project_id")

# Get cluster information
cluster_name = config.require("cluster_name")
cluster_location = config.require("cluster_location")

# Training configuration
training_image = config.get("training_image") or "nvcr.io/nvidia/nemo:25.02"
kueue_name = config.get("kueue_name") or "a3-queue"
total_gpus = config.require_int("total_gpus")
user = config.get("user") or "nemo-user"

# Helm chart path (relative to Pulumi project)
helm_chart_path = config.get("helm_chart_path") or "../infra/4-training/nemo-example"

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

# Generate unique release name with timestamp
timestamp = int(time.time())
release_name = f"{user}-nemo-gpt-5b-{timestamp}"

# Deploy NeMo training job using Helm
nemo_training = Chart(
    "nemo-training",
    config=ChartOpts(
        chart=helm_chart_path,
        namespace="default",
        values={
            "workload": {"image": training_image, "gpus": total_gpus},
            "queue": kueue_name,
        },
    ),
    opts=pulumi.ResourceOptions(provider=k8s_provider),
)

# Export outputs
pulumi.export("release_name", release_name)
pulumi.export("training_image", training_image)
pulumi.export("total_gpus", total_gpus)
pulumi.export("kueue_name", kueue_name)
