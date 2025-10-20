"""
NVIDIA NeMo on GKE - Cluster Setup Stage
Creates GKE cluster with A3 GPU nodes, multi-NIC networking, and Artifact Registry
"""

import pulumi
import pulumi_gcp as gcp
from gke_cluster import create_multi_nic_networks, create_gke_cluster

# Get configuration
config = pulumi.Config()
project_id = config.require("project_id")
gcp_config = pulumi.Config("gcp")
region = gcp_config.get("region") or "us-central1"

# Cluster configuration
zone = config.get("zone")  # Optional: if set, creates zonal cluster
cluster_prefix = config.get("cluster_prefix") or "gke-nemo-dev"
gke_version = config.get("gke_version")  # Optional: uses latest if not set

# Node pool configuration
node_count = config.get_int("node_count") or 2
node_type = config.get("node_type") or "a3-highgpu-8g"

# Default node pool configuration
nodepool_default_count = config.get_int("nodepool_default_count") or 1
nodepool_default_type = config.get("nodepool_default_type") or "e2-standard-4"

# Network configuration
existing_network = config.get_object("existing_network")  # Optional

# Create multi-NIC networks for A3 GPU nodes
network_config = create_multi_nic_networks(
    project_id=project_id,
    region=region,
    resource_prefix=cluster_prefix,
    existing_network=existing_network,
)

# Define node pools
node_pools = [
    {
        "zone": zone or region,
        "machine_type": node_type,
        "node_count": node_count,
    }
]

default_node_pool = {
    "zone": zone or region,
    "machine_type": nodepool_default_type,
    "node_count": nodepool_default_count,
}

# Create GKE cluster
cluster = create_gke_cluster(
    project_id=project_id,
    region=region,
    zone=zone,
    cluster_name=cluster_prefix,
    gke_version=gke_version,
    network_config=network_config,
    node_pools=node_pools,
    default_node_pool=default_node_pool,
    enable_dashboard=True,
)

# Create Artifact Registry repository
artifact_registry = gcp.artifactregistry.Repository(
    f"{cluster_prefix}-registry",
    repository_id=cluster_prefix,
    project=project_id,
    location=region,
    format="DOCKER",
    description=f"{cluster_prefix} docker repository",
)

# Calculate total GPU count (8 GPUs per a3-highgpu-8g node)
gpus_per_node = 8 if "a3-highgpu-8g" in node_type else 1
total_gpus = node_count * gpus_per_node

# Export outputs
pulumi.export("cluster_name", cluster.name)
pulumi.export("cluster_endpoint", cluster.endpoint)
pulumi.export("cluster_location", cluster.location)
pulumi.export("cluster_master_auth", cluster.master_auth)
pulumi.export("artifact_registry_url", artifact_registry.name)
pulumi.export("gpu_count", total_gpus)
pulumi.export("network_names", network_config["network_names"])
pulumi.export("subnetwork_names", network_config["subnetwork_names"])
