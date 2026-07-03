#!/usr/bin/env bash
# Mint an auth token and POST /process to kick off a dump run.
# Usage: scripts/trigger.sh [s3-prefix]   (defaults to a placeholder dump prefix)
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"

[ -f "$ROOT_DIR/.microvm" ] || { echo "!! run scripts/run_microvm.sh first"; exit 1; }
source "$ROOT_DIR/.microvm"

PREFIX="${1:-dumps/YYYY-MM-DD/}"

echo ">> Creating auth token for $MICROVM_ID"
token=$(aws_mvm create-microvm-auth-token \
  --microvm-identifier "$MICROVM_ID" \
  --expiration-in-minutes 30 \
  --allowed-ports '[{"allPorts":{}}]' \
  --query 'authToken' --output text)

echo ">> POST https://$ENDPOINT/process  (prefix=$PREFIX)"
curl -sS "https://$ENDPOINT/process" \
  -H "X-aws-proxy-auth: $token" \
  -H "Content-Type: application/json" \
  -d "{\"bucket\":\"$ARTIFACT_BUCKET\",\"prefix\":\"$PREFIX\"}" | python3 -m json.tool
