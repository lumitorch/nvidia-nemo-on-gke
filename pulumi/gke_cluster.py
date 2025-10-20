"""
GKE Cluster Setup Module
Creates GKE cluster with A3 node pools and multi-NIC networking for GPUDirect-TCPX
"""

import pulumi
import pulumi_gcp as gcp
from typing import Optional, List


def create_multi_nic_networks(
    project_id: str,
    region: str,
    resource_prefix: str,
    existing_network: Optional[dict] = None,
) -> dict:
    """
    Create multi-NIC networks for A3 GPU nodes.
    - NIC0: CPU network (primary)
    - NIC1-4: GPU networks for GPUDirect-TCPX
    """
    networks = []
    subnetworks = []
    network_names = []
    subnetwork_names = []

    # NIC0 - Primary CPU network
    if existing_network:
        # Use existing network
        nic0_network = gcp.compute.get_network(
            name=existing_network["network_name"], project=project_id
        )
        nic0_subnetwork = gcp.compute.get_subnetwork(
            name=existing_network["subnetwork_name"], project=project_id, region=region
        )
        networks.append(nic0_network)
        subnetworks.append(nic0_subnetwork)
        network_names.append(nic0_network.name)
        subnetwork_names.append(nic0_subnetwork.name)
    else:
        # Create new primary network
        nic0_network = gcp.compute.Network(
            f"{resource_prefix}-network",
            name=resource_prefix,
            project=project_id,
            auto_create_subnetworks=False,
            mtu=8896,
        )

        nic0_subnetwork = gcp.compute.Subnetwork(
            f"{resource_prefix}-subnet",
            name=resource_prefix,
            project=project_id,
            region=region,
            network=nic0_network.self_link,
            ip_cidr_range="10.0.0.0/19",
        )

        # Firewall rules for primary network
        gcp.compute.Firewall(
            f"{resource_prefix}-internal-ingress",
            name=f"{resource_prefix}-internal-ingress",
            project=project_id,
            network=nic0_network.self_link,
            direction="INGRESS",
            source_ranges=["10.0.0.0/8"],
            allows=[
                gcp.compute.FirewallAllowArgs(protocol="icmp"),
                gcp.compute.FirewallAllowArgs(protocol="tcp", ports=["0-65535"]),
                gcp.compute.FirewallAllowArgs(protocol="udp", ports=["0-65535"]),
            ],
        )

        gcp.compute.Firewall(
            f"{resource_prefix}-external-ingress",
            name=f"{resource_prefix}-external-ingress",
            project=project_id,
            network=nic0_network.self_link,
            direction="INGRESS",
            source_ranges=["0.0.0.0/0"],
            allows=[gcp.compute.FirewallAllowArgs(protocol="icmp")],
        )

        gcp.compute.Firewall(
            f"{resource_prefix}-iap-ssh",
            name=f"{resource_prefix}-iap-ssh",
            project=project_id,
            network=nic0_network.self_link,
            direction="INGRESS",
            source_ranges=["35.235.240.0/20"],
            allows=[gcp.compute.FirewallAllowArgs(protocol="tcp", ports=["22"])],
        )

        networks.append(nic0_network)
        subnetworks.append(nic0_subnetwork)
        network_names.append(nic0_network.name)
        subnetwork_names.append(nic0_subnetwork.name)

    # NIC1-4 - GPU networks for GPUDirect-TCPX
    for i in range(4):
        gpu_network = gcp.compute.Network(
            f"{resource_prefix}-gpu-network-{i}",
            name=f"{resource_prefix}-gpu-{i}",
            project=project_id,
            auto_create_subnetworks=False,
            mtu=8244,  # Optimized for GPUDirect-TCPX
        )

        gpu_subnetwork = gcp.compute.Subnetwork(
            f"{resource_prefix}-gpu-subnet-{i}",
            name=f"{resource_prefix}-gpu-{i}",
            project=project_id,
            region=region,
            network=gpu_network.self_link,
            ip_cidr_range=f"10.{i + 1}.0.0/19",
        )

        # Firewall rules for GPU networks
        gcp.compute.Firewall(
            f"{resource_prefix}-internal-ingress-gpu-{i}",
            name=f"{resource_prefix}-internal-ingress-gpu-{i}",
            project=project_id,
            network=gpu_network.self_link,
            direction="INGRESS",
            source_ranges=["10.0.0.0/8"],
            allows=[
                gcp.compute.FirewallAllowArgs(protocol="icmp"),
                gcp.compute.FirewallAllowArgs(protocol="tcp", ports=["0-65535"]),
                gcp.compute.FirewallAllowArgs(protocol="udp", ports=["0-65535"]),
            ],
        )

        networks.append(gpu_network)
        subnetworks.append(gpu_subnetwork)
        network_names.append(gpu_network.name)
        subnetwork_names.append(gpu_subnetwork.name)

    return {
        "networks": networks,
        "subnetworks": subnetworks,
        "network_names": network_names,
        "subnetwork_names": subnetwork_names,
        "primary_network": networks[0],
        "primary_subnetwork": subnetworks[0],
    }


def create_gke_cluster(
    project_id: str,
    region: str,
    zone: Optional[str],
    cluster_name: str,
    gke_version: Optional[str],
    network_config: dict,
    node_pools: List[dict],
    default_node_pool: dict,
    enable_dashboard: bool = True,
) -> gcp.container.Cluster:
    """
    Create GKE cluster with A3 GPU node pools and multi-NIC support.
    """
    # Determine if cluster is zonal or regional
    location = zone if zone else region

    # Get latest GKE version if not specified
    if not gke_version:
        versions = gcp.container.get_engine_versions(
            project=project_id, location=location
        )
        gke_version = versions.latest_master_version

    # Get default service account
    default_sa = gcp.compute.get_default_service_account(project=project_id)

    # Create GKE cluster
    cluster = gcp.container.Cluster(
        cluster_name,
        name=cluster_name,
        project=project_id,
        location=location,
        # Remove default node pool immediately
        remove_default_node_pool=True,
        initial_node_count=1,
        min_master_version=gke_version,
        deletion_protection=False,
        # Network configuration
        network=network_config["primary_network"].self_link,
        subnetwork=network_config["primary_subnetwork"].self_link,
        # Enable multi-NIC networking for GPUDirect-TCPX
        enable_multi_networking=True,
        # Dataplane V2 for advanced networking
        datapath_provider="ADVANCED_DATAPATH",
        networking_mode="VPC_NATIVE",
        ip_allocation_policy=gcp.container.ClusterIpAllocationPolicyArgs(
            cluster_ipv4_cidr_block="/14",
            services_ipv4_cidr_block="/20",
        ),
        # Workload Identity
        workload_identity_config=gcp.container.ClusterWorkloadIdentityConfigArgs(
            workload_pool=f"{project_id}.svc.id.goog"
        ),
        # Network policy (disabled for Dataplane V2)
        network_policy=gcp.container.ClusterNetworkPolicyArgs(
            enabled=False, provider="PROVIDER_UNSPECIFIED"
        ),
        # Master auth
        master_auth=gcp.container.ClusterMasterAuthArgs(
            client_certificate_config=gcp.container.ClusterMasterAuthClientCertificateConfigArgs(
                issue_client_certificate=False
            )
        ),
        master_authorized_networks_config=gcp.container.ClusterMasterAuthorizedNetworksConfigArgs(),
        # Enable shielded nodes
        enable_shielded_nodes=True,
        # Cluster autoscaling
        cluster_autoscaling=gcp.container.ClusterClusterAutoscalingArgs(
            enabled=False, autoscaling_profile="OPTIMIZE_UTILIZATION"
        ),
        # Release channel
        release_channel=gcp.container.ClusterReleaseChannelArgs(channel="UNSPECIFIED"),
        # Addons
        addons_config=gcp.container.ClusterAddonsConfigArgs(
            gce_persistent_disk_csi_driver_config=gcp.container.ClusterAddonsConfigGcePersistentDiskCsiDriverConfigArgs(
                enabled=True
            ),
            gcs_fuse_csi_driver_config=gcp.container.ClusterAddonsConfigGcsFuseCsiDriverConfigArgs(
                enabled=True
            ),
            gcp_filestore_csi_driver_config=gcp.container.ClusterAddonsConfigGcpFilestoreCsiDriverConfigArgs(
                enabled=True
            ),
        ),
        # Logging and monitoring
        logging_service="logging.googleapis.com/kubernetes",
        monitoring_service="monitoring.googleapis.com/kubernetes",
    )

    # Create default node pool
    gcp.container.NodePool(
        f"{cluster_name}-default-pool",
        name="np-default",
        project=project_id,
        cluster=cluster.name,
        location=default_node_pool.get("zone", location),
        node_count=default_node_pool.get("node_count", 1),
        node_config=gcp.container.NodePoolNodeConfigArgs(
            machine_type=default_node_pool.get("machine_type", "e2-standard-4"),
            service_account=default_sa.email,
            oauth_scopes=[
                "https://www.googleapis.com/auth/cloud-platform",
                "https://www.googleapis.com/auth/dataaccessauditlogging",
            ],
        ),
    )

    # Create GPU node pools
    gpu_node_pools = []
    for idx, pool_config in enumerate(node_pools):
        # Additional node network configs for GPU NICs
        additional_networks = []
        for i in range(1, len(network_config["networks"])):
            additional_networks.append(
                gcp.container.NodePoolNetworkConfigAdditionalNodeNetworkConfigArgs(
                    network=network_config["network_names"][i],
                    subnetwork=network_config["subnetwork_names"][i],
                )
            )

        node_pool = gcp.container.NodePool(
            f"{cluster_name}-gpu-pool-{idx}",
            name=f"np-{idx}",
            project=project_id,
            cluster=cluster.name,
            location=pool_config.get("zone", location),
            node_locations=[pool_config.get("zone", location)],
            node_count=pool_config.get("node_count", 1),
            # Node configuration
            node_config=gcp.container.NodePoolNodeConfigArgs(
                machine_type=pool_config.get("machine_type", "a3-highgpu-8g"),
                service_account=default_sa.email,
                image_type="COS_CONTAINERD",
                disk_size_gb=100,
                disk_type="pd-balanced",
                # Local SSDs for training data
                ephemeral_storage_local_ssd_config=gcp.container.NodePoolNodeConfigEphemeralStorageLocalSsdConfigArgs(
                    local_ssd_count=16
                ),
                # Enable gVNIC for better network performance
                gvnic=gcp.container.NodePoolNodeConfigGvnicArgs(enabled=True),
                # Shielded instance config
                shielded_instance_config=gcp.container.NodePoolNodeConfigShieldedInstanceConfigArgs(
                    enable_secure_boot=True, enable_integrity_monitoring=True
                ),
                # Workload metadata
                workload_metadata_config=gcp.container.NodePoolNodeConfigWorkloadMetadataConfigArgs(
                    mode="GKE_METADATA"
                ),
                metadata={"disable-legacy-endpoints": "true"},
                labels={"cloud.google.com/gke-kdump-enabled": "true"},
                oauth_scopes=[
                    "https://www.googleapis.com/auth/cloud-platform",
                    "https://www.googleapis.com/auth/dataaccessauditlogging",
                ],
            ),
            # Multi-NIC configuration
            network_config=gcp.container.NodePoolNetworkConfigArgs(
                additional_node_network_configs=additional_networks
            ),
            # Management settings
            management=gcp.container.NodePoolManagementArgs(
                auto_repair=True, auto_upgrade=False
            ),
            upgrade_settings=gcp.container.NodePoolUpgradeSettingsArgs(
                max_surge=0, max_unavailable=1
            ),
        )
        gpu_node_pools.append(node_pool)

    # Grant necessary IAM roles to service account
    gcp.projects.IAMMember(
        f"{cluster_name}-sa-log-writer",
        project=project_id,
        role="roles/logging.logWriter",
        member=pulumi.Output.concat("serviceAccount:", default_sa.email),
    )

    gcp.projects.IAMMember(
        f"{cluster_name}-sa-metric-writer",
        project=project_id,
        role="roles/monitoring.metricWriter",
        member=pulumi.Output.concat("serviceAccount:", default_sa.email),
    )

    gcp.projects.IAMMember(
        f"{cluster_name}-sa-monitoring-viewer",
        project=project_id,
        role="roles/monitoring.viewer",
        member=pulumi.Output.concat("serviceAccount:", default_sa.email),
    )

    return cluster
