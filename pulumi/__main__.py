"""
NVIDIA NeMo on GKE - Pulumi Migration
Bootstrap: Project services, GCS bucket for state management
"""

import pulumi
import pulumi_gcp as gcp

# Get configuration
config = pulumi.Config()
project_id = config.require("project_id")
gcp_config = pulumi.Config("gcp")
region = gcp_config.get("region") or "us-central1"

# Configuration for state bucket
state_bucket_name = config.require("state_bucket_name")
state_bucket_location = config.get("state_bucket_location") or region
deletion_protection = config.get_bool("deletion_protection") or True

# Additional services to enable beyond defaults
additional_services = config.get_object("additional_services") or []

# Default services required for NeMo on GKE
default_services = [
    "artifactregistry.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "container.googleapis.com",
    "compute.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "logging.googleapis.com",
    "stackdriver.googleapis.com",
    "storage.googleapis.com",
    "file.googleapis.com",  # For Filestore
]

# Combine default and additional services
all_services = list(set(default_services + list(additional_services)))

# Enable required GCP services
enabled_services = []
for service in all_services:
    svc = gcp.projects.Service(
        f"service-{service.replace('.', '-')}",
        project=project_id,
        service=service,
        disable_on_destroy=False,
    )
    enabled_services.append(svc)

# Determine storage class based on location
# Multi-regional if location is a multi-region (e.g., "US", "EU")
# Regional if location is a specific region (e.g., "us-central1")
storage_class = (
    "MULTI_REGIONAL" if len(state_bucket_location.split("-")) < 2 else "REGIONAL"
)

# Create GCS bucket for Pulumi state (analogous to Terraform state bucket)
state_bucket = gcp.storage.Bucket(
    "state-bucket",
    name=state_bucket_name,
    location=state_bucket_location,
    storage_class=storage_class,
    versioning=gcp.storage.BucketVersioningArgs(enabled=True),
    force_destroy=not deletion_protection,
    uniform_bucket_level_access=True,
    opts=pulumi.ResourceOptions(depends_on=enabled_services),
)

# Export outputs
pulumi.export("state_bucket_name", state_bucket.name)
pulumi.export("state_bucket_url", state_bucket.url)
pulumi.export("region", state_bucket_location)
pulumi.export("project_id", project_id)
pulumi.export("enabled_services", all_services)
