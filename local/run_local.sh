#!/usr/bin/env bash
# Run the processor locally with zero AWS. Two modes:
#   scripts default (uvicorn):  bash local/run_local.sh
#   docker (exercises image):   MODE=docker bash local/run_local.sh
#
# Then in another shell:
#   curl localhost:8080/aws/lambda-microvms/runtime/v1/ready
#   curl -XPOST localhost:8080/process -H 'Content-Type: application/json' \
#        -d '{"prefix":"local/data"}'
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

MODE="${MODE:-uvicorn}"

echo ">> Generating sample data"
python3 local/generate_sample_data.py

export DATA_SOURCE=local
export LOCAL_DATA_DIR="local/data"
export LOCAL_OUTPUT_DIR="local/out"

if [ "$MODE" = "docker" ]; then
  echo ">> Building image"
  docker build -t dump-processor .
  echo ">> Running container on :8080 (Ctrl-C to stop)"
  docker run --rm -p 8080:8080 \
    -e DATA_SOURCE=local -e LOCAL_DATA_DIR=/app/local/data -e LOCAL_OUTPUT_DIR=/app/local/out \
    -v "$ROOT_DIR/local:/app/local" \
    dump-processor
else
  echo ">> Starting uvicorn on :8080 (Ctrl-C to stop)"
  uvicorn app.server:app --host 0.0.0.0 --port 8080
fi
