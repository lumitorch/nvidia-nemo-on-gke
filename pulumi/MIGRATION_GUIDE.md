# Terraform to Pulumi Migration Guide

This document provides a detailed guide for migrating from the Terraform implementation to the Pulumi implementation of the NVIDIA NeMo on GKE infrastructure.

## Overview

The Pulumi migration maintains the same 4-stage deployment structure as the original Terraform project:

| Stage | Terraform | Pulumi | Purpose |
|-------|-----------|--------|---------|
| 1 | `infra/1-bootstrap` | `__main__.py` (bootstrap) | Project services, GCS bucket |
| 2 | `infra/2-setup` | `cluster_setup.py` | GKE cluster, networking, Artifact Registry |
| 3 | `infra/3-config` | `cluster_config.py` | Kueue, Filestore, TensorBoard |
| 4 | `infra/4-training` | `training_deployment.py` | NeMo training jobs |

## Key Differences

### 1. State Management

**Terraform**:
```hcl
terraform {
  backend "gcs" {
    bucket = "terraform-state-bucket"
    prefix = "terraform/state"
  }
}
```

**Pulumi**:
```bash
# Use Pulumi Cloud (default)
pulumi login

# Or use GCS backend
pulumi login gs://pulumi-state-bucket
```

### 2. Configuration

**Terraform** (`terraform.auto.tfvars`):
```hcl
project_id = "my-project"
zone = "us-central1-a"
cluster_prefix = "gke-nemo-dev"
```

**Pulumi** (`Pulumi.dev.yaml`):
```yaml
config:
  project_id: "my-project"
  zone: "us-central1-a"
  cluster_prefix: "gke-nemo-dev"
```

### 3. Module Structure

**Terraform**:
```hcl
module "bootstrap" {
  source = "../terraform/modules/bootstrap"
  project_id = var.project_id
  tf_state_bucket = var.tf_state_bucket
}
```

**Pulumi**:
```python
from gke_cluster import create_multi_nic_networks, create_gke_cluster

network_config = create_multi_nic_networks(
    project_id=project_id,
    region=region,
    resource_prefix=cluster_prefix
)
```

### 4. Resource Naming

**Terraform**: Uses `count` and `for_each` for resource iteration
```hcl
resource "google_compute_network" "gpus" {
  count = 4
  name = "${var.resource_prefix}-gpu-${count.index}"
}
```

**Pulumi**: Uses Python loops
```python
for i in range(4):
    gpu_network = gcp.compute.Network(
        f"{resource_prefix}-gpu-network-{i}",
        name=f"{resource_prefix}-gpu-{i}"
    )
```

### 5. Outputs

**Terraform**:
```hcl
output "cluster_name" {
  value = module.a3-gke.name
}
```

**Pulumi**:
```python
pulumi.export("cluster_name", cluster.name)
```

## Migration Steps

### Step 1: Install Pulumi

```bash
# Install Pulumi CLI
curl -fsSL https://get.pulumi.com | sh

# Verify installation
pulumi version
```

### Step 2: Set Up Python Environment

```bash
cd pulumi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Step 3: Configure GCP Credentials

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project [PROJECT_ID]
```

### Step 4: Initialize Pulumi Stacks

Create separate stacks for each stage:

```bash
# Bootstrap stack
pulumi stack init dev

# Cluster setup stack
pulumi stack init cluster

# Cluster config stack
pulumi stack init config

# Training stack
pulumi stack init training
```

### Step 5: Migrate Configuration

For each stage, copy values from `terraform.auto.tfvars` to the corresponding `Pulumi.*.yaml` file.

**Example**: Bootstrap stage

Terraform (`1-bootstrap/terraform.auto.tfvars`):
```hcl
project_id = "my-gcp-project"
tf_state_bucket = {
  name     = "my-terraform-state"
  location = "us-central1"
}
```

Pulumi (`Pulumi.dev.yaml`):
```yaml
config:
  project_id: "my-gcp-project"
  state_bucket_name: "my-pulumi-state"
  state_bucket_location: "us-central1"
```

### Step 6: Deploy Each Stage

Deploy stages in order:

```bash
# Stage 1: Bootstrap
pulumi stack select dev
pulumi up

# Stage 2: Cluster Setup
pulumi stack select cluster
pulumi up

# Stage 3: Cluster Configuration
pulumi stack select config
pulumi up

# Stage 4: Training Deployment
pulumi stack select training
pulumi up
```

## Feature Comparison

### Multi-NIC Networking

Both implementations create 5 VPCs for GPUDirect-TCPX:

**Terraform**:
```hcl
resource "google_compute_network" "gpus" {
  count = 4
  auto_create_subnetworks = false
  mtu = 8244
  name = "${var.resource_prefix}-gpu-${count.index}"
}
```

**Pulumi**:
```python
for i in range(4):
    gpu_network = gcp.compute.Network(
        f"{resource_prefix}-gpu-network-{i}",
        name=f"{resource_prefix}-gpu-{i}",
        auto_create_subnetworks=False,
        mtu=8244
    )
```

### Kueue Integration

**Terraform**: Uses `null_resource` with `kubectl` commands
```hcl
resource "null_resource" "install_kueue" {
  provisioner "local-exec" {
    command = <<EOT
    kubectl apply -f kueue.yaml
    EOT
  }
}
```

**Pulumi**: Uses private registry component
```python
from lumitorch_kueue_component import Kueue, KueueArgs

kueue = Kueue(
    "kueue-system",
    KueueArgs(
        version=kueue_version,
        gpu_flavor=gpu_flavor,
        total_gpus=total_gpus
    )
)
```

### Helm Charts

**Terraform**:
```hcl
resource "helm_release" "nemo_example" {
  name  = "${var.user}-nemo-gpt-5b-${local.formatted_datetime}"
  chart = "./nemo-example/"
  
  set {
    name  = "workload.image"
    value = var.training_image_name
  }
}
```

**Pulumi**:
```python
from pulumi_kubernetes.helm.v3 import Chart, ChartOpts

nemo_training = Chart(
    "nemo-training",
    config=ChartOpts(
        chart=helm_chart_path,
        values={
            "workload": {"image": training_image}
        }
    )
)
```

## Validation

After migration, validate that both implementations produce equivalent infrastructure:

### 1. Compare Resources

**Terraform**:
```bash
terraform state list
```

**Pulumi**:
```bash
pulumi stack --show-urns
```

### 2. Compare Outputs

**Terraform**:
```bash
terraform output
```

**Pulumi**:
```bash
pulumi stack output
```

### 3. Verify Cluster

```bash
# Get cluster credentials
gcloud container clusters get-credentials [CLUSTER_NAME] --region [REGION]

# Check nodes
kubectl get nodes

# Check GPU availability
kubectl describe nodes | grep nvidia.com/gpu

# Check Kueue
kubectl get clusterqueues
kubectl get localqueues -n train
```

## Advantages of Pulumi

### 1. Type Safety

Pulumi provides compile-time type checking:

```python
# This will be caught by pyright before deployment
cluster = gcp.container.Cluster(
    "my-cluster",
    location="invalid-location"  # Type error!
)
```

### 2. Programming Language Features

Use Python's full capabilities:

```python
# Conditional logic
if enable_monitoring:
    monitoring = create_monitoring_stack()

# List comprehensions
networks = [
    create_network(f"vpc-{i}")
    for i in range(4)
]

# Functions and classes
def create_gpu_node_pool(name: str, count: int) -> gcp.container.NodePool:
    return gcp.container.NodePool(...)
```

### 3. Private Registry Components

Easily integrate organization-specific components:

```bash
pulumi package add git://github.com/lumitorch/kueue
```

```python
from lumitorch_kueue_component import Kueue
```

### 4. Testing

Write unit tests for infrastructure:

```python
import unittest
from pulumi import runtime

class TestInfrastructure(unittest.TestCase):
    @pulumi.runtime.test
    def test_cluster_creation(self):
        # Test infrastructure code
        pass
```

## Troubleshooting

### Issue: Import Errors

**Problem**: `ModuleNotFoundError: No module named 'lumitorch_kueue_component'`

**Solution**:
```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### Issue: Authentication Errors

**Problem**: `Error: google: could not find default credentials`

**Solution**:
```bash
gcloud auth application-default login
```

### Issue: State Conflicts

**Problem**: Resources already exist from Terraform

**Solution**: Import existing resources or destroy Terraform-managed resources first:
```bash
# Option 1: Import (recommended)
pulumi import gcp:container/cluster:Cluster my-cluster [CLUSTER_ID]

# Option 2: Destroy Terraform resources
cd ../infra/2-setup
terraform destroy
```

## Best Practices

### 1. Use Stack References

Share outputs between stacks:

```python
# In cluster_config.py
cluster_stack = pulumi.StackReference("organization/project/cluster")
cluster_name = cluster_stack.get_output("cluster_name")
```

### 2. Organize Code

Keep related resources together:

```python
# gke_cluster.py - GKE-specific resources
# storage.py - Storage resources
# networking.py - Network resources
```

### 3. Use Configuration

Externalize all environment-specific values:

```python
config = pulumi.Config()
project_id = config.require("project_id")
region = config.get("region") or "us-central1"
```

### 4. Validate Before Deployment

Run validation tools:

```bash
pyright .
black .
ruff check .
```

### 5. Use Resource Options

Control resource behavior:

```python
cluster = gcp.container.Cluster(
    "my-cluster",
    ...,
    opts=pulumi.ResourceOptions(
        protect=True,  # Prevent deletion
        depends_on=[network]  # Explicit dependency
    )
)
```

## Next Steps

1. **Test the Migration**: Deploy to a test environment first
2. **Validate Outputs**: Compare Terraform and Pulumi outputs
3. **Update CI/CD**: Integrate Pulumi into your deployment pipelines
4. **Train Team**: Ensure team members understand Pulumi concepts
5. **Monitor**: Set up monitoring for Pulumi deployments

## Resources

- [Pulumi Documentation](https://www.pulumi.com/docs/)
- [Pulumi GCP Provider](https://www.pulumi.com/registry/packages/gcp/)
- [Pulumi Kubernetes Provider](https://www.pulumi.com/registry/packages/kubernetes/)
- [Terraform to Pulumi Converter](https://www.pulumi.com/tf2pulumi/)

## Support

For issues or questions:
1. Check the [Pulumi Community Slack](https://slack.pulumi.com/)
2. Review [Pulumi Examples](https://github.com/pulumi/examples)
3. Consult the original Terraform project documentation
