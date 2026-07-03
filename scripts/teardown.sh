#!/usr/bin/env bash
# Terminate the running MicroVM to stop charges.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"

[ -f "$ROOT_DIR/.microvm" ] || { echo "!! no .microvm file; nothing to terminate"; exit 0; }
source "$ROOT_DIR/.microvm"

echo ">> Terminating $MICROVM_ID"
aws_mvm terminate-microvm --microvm-identifier "$MICROVM_ID"
rm -f "$ROOT_DIR/.microvm"
echo ">> Done. (Image $IMAGE_NAME still exists — delete-microvm-image to remove it.)"
