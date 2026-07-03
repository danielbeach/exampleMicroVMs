#!/usr/bin/env bash
# Ship new app code: re-zip, re-upload, and trigger a new image version build.
# --base-image-arn and --build-role-arn are required on every update call.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"

cd "$ROOT_DIR"

echo ">> Re-packaging + uploading app.zip"
rm -f app.zip
zip -r app.zip app Dockerfile requirements.txt sample_data >/dev/null
aws s3 cp app.zip "s3://$ARTIFACT_BUCKET/$ARTIFACT_KEY" --profile "$AWS_CLI_PROFILE" --region "$AWS_REGION"

echo ">> Updating image $IMAGE_NAME"
aws_mvm update-microvm-image \
  --image-identifier "$IMAGE_ARN" \
  --code-artifact "uri=s3://$ARTIFACT_BUCKET/$ARTIFACT_KEY" \
  --base-image-arn "$BASE_IMAGE_ARN" \
  --build-role-arn "$BUILD_ROLE_ARN" \
  --resources "[{\"minimumMemoryInMiB\": $MEMORY_MIB}]" \
  --description "Updated app code"

echo ">> Update submitted. Poll: aws lambda-microvms get-microvm-image --image-identifier $IMAGE_ARN"
