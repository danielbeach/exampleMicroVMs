#!/usr/bin/env bash
# Package the app, upload to S3, and create the MicroVM image (poll until CREATED).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"

cd "$ROOT_DIR"

echo ">> Packaging app.zip"
rm -f app.zip
zip -r app.zip app Dockerfile requirements.txt sample_data >/dev/null

echo ">> Uploading to s3://$ARTIFACT_BUCKET/$ARTIFACT_KEY"
aws s3 cp app.zip "s3://$ARTIFACT_BUCKET/$ARTIFACT_KEY" --profile "$AWS_CLI_PROFILE" --region "$AWS_REGION"

echo ">> Creating MicroVM image: $IMAGE_NAME"
aws_mvm create-microvm-image \
  --name "$IMAGE_NAME" \
  --code-artifact "uri=s3://$ARTIFACT_BUCKET/$ARTIFACT_KEY" \
  --base-image-arn "$BASE_IMAGE_ARN" \
  --build-role-arn "$BUILD_ROLE_ARN" \
  --resources "[{\"minimumMemoryInMiB\": $MEMORY_MIB}]" \
  --environment-variables "OUTPUT_BUCKET=$OUTPUT_BUCKET,OUTPUT_PREFIX=$OUTPUT_PREFIX,DATA_SOURCE=s3"

echo ">> Waiting for image to reach CREATED (Ctrl-C to stop polling)"
while true; do
  state=$(aws_mvm get-microvm-image --image-identifier "$IMAGE_ARN" \
    --query 'state' --output text)
  echo "   state=$state"
  case "$state" in
    CREATED) echo ">> Image ready."; break ;;
    CREATE_FAILED) echo "!! Build failed. Check CloudWatch: /aws/lambda-microvms/$IMAGE_NAME"; exit 1 ;;
  esac
  sleep 10
done
