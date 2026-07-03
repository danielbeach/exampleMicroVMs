#!/usr/bin/env bash
# Launch a MicroVM from the image, poll to RUNNING, and print its endpoint + id.
# Writes the id/endpoint to .microvm so trigger.sh / teardown.sh can pick them up.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"

echo ">> Running MicroVM from image: $IMAGE_NAME"
run_json=$(aws_mvm run-microvm \
  --image-identifier "$IMAGE_ARN" \
  --execution-role-arn "$EXECUTION_ROLE_ARN" \
  --ingress-network-connectors "$INGRESS_CONNECTOR" \
  --egress-network-connectors "$EGRESS_CONNECTOR" \
  --idle-policy '{"autoResumeEnabled":true,"maxIdleDurationSeconds":900,"suspendedDurationSeconds":300}')

MICROVM_ID=$(echo "$run_json" | python3 -c 'import sys,json;print(json.load(sys.stdin)["microvmId"])')
ENDPOINT=$(echo "$run_json" | python3 -c 'import sys,json;print(json.load(sys.stdin)["endpoint"])')

echo ">> microvmId=$MICROVM_ID"
echo ">> endpoint=$ENDPOINT"

while true; do
  state=$(aws_mvm get-microvm --microvm-identifier "$MICROVM_ID" \
    --query 'state' --output text)
  echo "   state=$state"
  [ "$state" = "RUNNING" ] && break
  sleep 5
done

printf 'MICROVM_ID=%s\nENDPOINT=%s\n' "$MICROVM_ID" "$ENDPOINT" > "$ROOT_DIR/.microvm"
echo ">> Running. Saved id/endpoint to .microvm — now run scripts/trigger.sh"
