# NVIDIA NeMo on GKE - Pulumi Migration

This directory contains the Pulumi infrastructure-as-code migration of the NVIDIA NeMo on GKE project. The infrastructure is organized into multiple stages that mirror the original Terraform structure.

## Overview

This Pulumi project deploys the complete infrastructure for training NVIDIA NeMo models on Google Kubernetes Engine (GKE) with A3 machines (H100 GPUs). The infrastructure includes:

- **Bootstrap**: GCP project services and GCS bucket for state management
- **Cluster Setup**: GKE cluster with A3 GPU nodes and multi-NIC networking
- **Cluster Configuration**: Kueue, Filestore storage, multi-NIC device mode, and TensorBoard
- **Training Deployment**: Helm-based NeMo training job deployment

## Prerequisites

### Hardware Requirements
- Access to A3 VMs with NVIDIA H100 GPUs
- GPU quota: `NVIDIA_H100_GPUS` in your GCP project

### Software Requirements
1. [Pulumi CLI](https://www.pulumi.com/docs/get-started/install/)
2. [Python 3.8+](https://www.python.org/downloads/)
3. [Google Cloud SDK (gcloud)](https://cloud.google.com/sdk/docs/install)
4. [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl/)
5. [gke-gcloud-auth-plugin](https://cloud.google.com/kubernetes-engine/docs/how-to/cluster-access-for-kubectl#install_plugin)

## Project Structure

```
pulumi/
├── __main__.py                 # Bootstrap stage (project services, GCS bucket)
├── gke_cluster.py             # GKE cluster module with multi-NIC networking
├── cluster_setup.py           # Cluster setup stage (GKE, Artifact Registry)
├── cluster_config.py          # Cluster configuration stage (Kueue, Filestore, TensorBoard)
├── training_deployment.py     # Training deployment stage (Helm-based NeMo jobs)
├── Pulumi.yaml               # Pulumi project configuration
├── Pulumi.dev.yaml           # Bootstrap stage configuration
├── Pulumi.cluster.yaml       # Cluster setup stage configuration
├── Pulumi.config.yaml        # Cluster configuration stage configuration
├── Pulumi.training.yaml      # Training deployment stage configuration
├── requirements.txt          # Python dependencies
└── README.md                 # This file
```

## Setup Instructions

### 1. Configure Google Cloud

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project [PROJECT_ID]
```

### 2. Install Dependencies

```bash
cd pulumi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Initialize Pulumi

```bash
pulumi login  # Or use pulumi login --local for local state
```

## Deployment Stages

The infrastructure is deployed in 4 stages. Each stage can be deployed independently or as part of a complete deployment.

### Stage 1: Bootstrap

Enables required GCP services and creates a GCS bucket for state management.

**Configuration**: Edit `Pulumi.dev.yaml`

```yaml
config:
  project_id: "your-gcp-project-id"
  gcp:region: "us-central1"
  state_bucket_name: "your-unique-bucket-name"
  state_bucket_location: "us-central1"
  deletion_protection: "true"
```

**Deploy**:
```bash
pulumi stack init dev
pulumi config set-all --path Pulumi.dev.yaml
pulumi up
```

### Stage 2: Cluster Setup

Creates GKE cluster with A3 GPU nodes, multi-NIC networking, and Artifact Registry.

**Configuration**: Edit `Pulumi.cluster.yaml`

```yaml
config:
  project_id: "your-gcp-project-id"
  gcp:region: "us-central1"
  zone: "us-central1-a"
  cluster_prefix: "gke-nemo-dev"
  node_count: 2
  node_type: "a3-highgpu-8g"
```

**Deploy**:
```bash
pulumi stack init cluster
pulumi config set-all --path Pulumi.cluster.yaml
# Update __main__.py to import cluster_setup instead of bootstrap
pulumi up
```

**Note**: You'll need to modify `__main__.py` to import the appropriate stage module, or create separate Pulumi projects for each stage.

### Stage 3: Cluster Configuration

Configures Kueue for job management, Filestore for storage, multi-NIC device mode, and TensorBoard.

**Configuration**: Edit `Pulumi.config.yaml`

```yaml
config:
  project_id: "your-gcp-project-id"
  gcp:region: "us-central1"
  cluster_name: "gke-nemo-dev"
  cluster_location: "us-central1-a"
  kueue_version: "v0.13.4"
  gpu_flavor: "a100"
  total_gpus: 16
  storage_tier: "BASIC_HDD"
  storage_size: "1Ti"
```

**Deploy**:
```bash
pulumi stack init config
pulumi config set-all --path Pulumi.config.yaml
# Update __main__.py to import cluster_config
pulumi up
```

### Stage 4: Training Deployment

Deploys NeMo training jobs using Helm.

**Configuration**: Edit `Pulumi.training.yaml`

```yaml
config:
  project_id: "your-gcp-project-id"
  cluster_name: "gke-nemo-dev"
  cluster_location: "us-central1-a"
  training_image: "nvcr.io/nvidia/nemo:25.02"
  kueue_name: "a3-queue"
  total_gpus: 16
  user: "nemo-user"
```

**Deploy**:
```bash
pulumi stack init training
pulumi config set-all --path Pulumi.training.yaml
# Update __main__.py to import training_deployment
pulumi up
```

## Key Features

### Multi-NIC Networking for GPUDirect-TCPX

The cluster setup creates 5 VPCs:
- **NIC0**: Primary CPU network (10.0.0.0/19)
- **NIC1-4**: GPU networks for GPUDirect-TCPX (10.1.0.0/19 - 10.4.0.0/19)

This configuration enables high-performance GPU-to-GPU communication for distributed training.

### Kueue Integration

The cluster configuration uses the private registry Kueue component for job queue management. This provides:
- Resource quotas and fair sharing
- Job prioritization
- GPU resource management

### Filestore Storage

A Filestore instance is provisioned for:
- Training data storage
- Model checkpoints
- TensorBoard logs

### TensorBoard

TensorBoard is automatically deployed for monitoring training progress.

## Private Registry Components

This migration leverages private registry components:
- **kueue-component**: Job queue management for GPU workloads

To add more private registry components:
```bash
pulumi package add git://github.com/lumitorch/[component-name]
```

## Validation

After each stage, validate the deployment:

```bash
# Check Pulumi outputs
pulumi stack output

# For cluster stages, verify with kubectl
gcloud container clusters get-credentials [CLUSTER_NAME] --region [REGION]
kubectl get nodes
kubectl get pods -A
```

## Monitoring

### TensorBoard Access

```bash
# Port forward to TensorBoard
kubectl port-forward -n default svc/tensorboard 6006:6006

# Access at http://localhost:6006
```

### Kueue Status

```bash
# Check cluster queues
kubectl get clusterqueues

# Check local queues
kubectl get localqueues -n train

# Check workloads
kubectl get workloads -A
```

## Teardown

To destroy the infrastructure in reverse order:

```bash
# Stage 4: Training
pulumi stack select training
pulumi destroy

# Stage 3: Configuration
pulumi stack select config
pulumi destroy

# Stage 2: Cluster
pulumi stack select cluster
pulumi destroy

# Stage 1: Bootstrap
pulumi stack select dev
pulumi destroy
```

## Differences from Terraform

### Advantages of Pulumi

1. **Type Safety**: Python type checking with pyright catches errors before deployment
2. **Private Registry**: Easy integration with organization-specific components
3. **Programmatic**: Full Python programming capabilities for complex logic
4. **Unified Language**: Same language for infrastructure and application code

### Migration Notes

- Terraform modules are converted to Python functions and classes
- Terraform state is replaced with Pulumi state (can use GCS backend)
- Helm charts are deployed using Pulumi's Helm provider
- Multi-stage deployment mirrors Terraform's directory structure

## Troubleshooting

### Common Issues

1. **GPU Quota**: Ensure you have sufficient `NVIDIA_H100_GPUS` quota
2. **Kueue Installation**: Wait 30-60 seconds after Kueue installation before deploying workloads
3. **Filestore PVC**: PVC binding can take up to 20 minutes
4. **Authentication**: Ensure `gke-gcloud-auth-plugin` is installed and in PATH

### Validation Commands

```bash
# Check GPU nodes
kubectl get nodes -l cloud.google.com/gke-accelerator=nvidia-h100-80gb

# Check GPU availability
kubectl describe nodes | grep nvidia.com/gpu

# Check Kueue
kubectl get pods -n kueue-system

# Check TensorBoard
kubectl get pods -n default | grep tensorboard
```

## Contributing

This is a migration of the original Terraform project. For issues or improvements, please refer to the main project repository.

## License

Copyright 2024 Google LLC

Licensed under the Apache License, Version 2.0
