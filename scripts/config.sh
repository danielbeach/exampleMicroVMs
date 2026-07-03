#!/usr/bin/env bash
# Shared settings for the MicroVM deploy scripts. Override any of these via your shell:
#   export ARTIFACT_BUCKET=my-bucket
#   export BUILD_ROLE_ARN=arn:aws:iam::123456789012:role/MicrovmBuildRole
set -euo pipefail

: "${AWS_REGION:=us-east-1}"
: "${AWS_CLI_PROFILE:=default}"
: "${IMAGE_NAME:=customer-dump-processor}"
# Baseline memory for the image; the MicroVM bursts up to 4× this. Streaming keeps peak
# memory bounded, but the dump is large so give it more headroom than the 2 GiB default.
# Max the base MicroVM image supports is 8192 MiB (bursts up to 4× → ~32 GiB); the
# bounded-memory streaming design is what keeps the large dump within that ceiling.
: "${MEMORY_MIB:=8192}"

# Full image ARN — the lambda-microvms API's --image-identifier requires the ARN, not the name.
: "${ACCOUNT_ID:=$(aws sts get-caller-identity --profile "$AWS_CLI_PROFILE" --query Account --output text)}"
: "${IMAGE_ARN:=arn:aws:lambda:${AWS_REGION}:${ACCOUNT_ID}:microvm-image:${IMAGE_NAME}}"

# S3 bucket that holds the zipped code artifact Lambda downloads at build time.
: "${ARTIFACT_BUCKET:?set ARTIFACT_BUCKET to an S3 bucket you own}"
: "${ARTIFACT_KEY:=microvm/app.zip}"

# IAM role Lambda assumes during the image build (see iam/ + README).
: "${BUILD_ROLE_ARN:?set BUILD_ROLE_ARN to your build role ARN}"

# IAM role the running MicroVM assumes at runtime — grants boto3 inside the VM its S3
# read/write. Without it the VM has no AWS credentials and /process 500s (see iam/ + README).
: "${EXECUTION_ROLE_ARN:=arn:aws:iam::${ACCOUNT_ID}:role/MicrovmRuntimeRole}"

# Lambda-managed MicroVM base image (the OS layer), latest al2023.
: "${BASE_IMAGE_ARN:=arn:aws:lambda:${AWS_REGION}:aws:microvm-image:al2023-1}"

# Where the processor writes report.md / stats.json / dump.parquet. Baked into the
# image as an env var so the running MicroVM knows its output destination.
: "${OUTPUT_BUCKET:=$ARTIFACT_BUCKET}"
: "${OUTPUT_PREFIX:=processed/}"

# Lambda-managed network connectors: inbound HTTPS on all ports, outbound internet.
: "${INGRESS_CONNECTOR:=arn:aws:lambda:${AWS_REGION}:aws:network-connector:aws-network-connector:ALL_INGRESS}"
: "${EGRESS_CONNECTOR:=arn:aws:lambda:${AWS_REGION}:aws:network-connector:aws-network-connector:INTERNET_EGRESS}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

aws_mvm() { aws lambda-microvms --profile "$AWS_CLI_PROFILE" --region "$AWS_REGION" "$@"; }
