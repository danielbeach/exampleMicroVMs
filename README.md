# Automated Customer Data-Dump Processing — on an AWS Lambda MicroVM

A customer periodically dumps large amounts of historical data as **many CSV files** into
`s3://your-bucket/dumps/YYYY-MM-DD/`. The business needs two things:

1. **Process** the incoming data.
2. **Immediately report** metadata/stats about the dump to the relevant business unit.

Crucially, the report describes the **entire dump** — all files together — not each file alone.

This project runs that job inside an **AWS Lambda MicroVM**: a long-lived Python HTTP app that
Lambda snapshots fully-initialized and resumes on demand.

## Why a MicroVM and not per-file Lambda functions?

The report is a **dump-wide aggregate**: total rows across all files, schema drift *between*
files, duplicate rows across the whole set, the global date span, per-customer totals. Those stats
require every file loaded into **one process at once**.

- **Lambda-function-per-file** fans out cleanly for the *processing*, but then you need a **second
  aggregation stage** (Step Functions + a reducer over intermediate state) to compute anything
  dump-wide. More moving parts, more state to coordinate.
- **One MicroVM** loads the whole dump, computes every dump-wide stat in a single pass, writes the
  report once. It also gives **VM-level isolation** for processing *untrusted* customer data.

> Honest note: a pure "one file lands → process → notify" job is textbook S3-event Lambda. The
> MicroVM earns its place here specifically because of the **whole-dump aggregation** and the
> **isolation** for untrusted input.

## How it works

```
zip(app + Dockerfile) ─► S3 ─► create-microvm-image ─► run-microvm ─► auth token ─► POST /process
                               (Lambda runs Dockerfile,     (Firecracker         │
                                starts app, snapshots)        snapshot resume)    ▼
                                                          load all CSVs (Polars) → dump-wide stats
                                                          → write dump.parquet + report.md + stats.json
```

The app (`app/server.py`, FastAPI + uvicorn on port 8080) exposes:

| Path | Purpose |
|------|---------|
| `GET /aws/lambda-microvms/runtime/v1/ready` | **MicroVM build hook** — 503 until initialized, then 200 so Lambda snapshots. |
| `GET /aws/lambda-microvms/runtime/v1/validate` | **MicroVM validate hook** — runs the full pipeline over the bundled `sample_data/` to warm the snapshot. |
| `POST /process` | Load the whole dump, compute stats, write report + Parquet. Returns the stats JSON. |
| `GET /health` | Liveness. |

The **report** (`report.md`) and `stats.json` are written back to storage next to a consolidated,
deduplicated `dump.parquet`. In the real path that's S3; in the demo it's `local/out/`. (Swapping
the report sink for Slack/SES later is a one-function change in `app/report.py`.)

### Dump-wide stats computed (`app/processing.py`)

File count + total/per-file bytes · total + per-file row counts · union schema with per-file
**schema drift** · per-column dtype / null rate / distinct / numeric min-max-mean · detected
**date span** · **duplicate-row** count · **per-customer** row totals.

## Quickstart — local, zero AWS

```bash
uv sync                     # or: pip install -r requirements.txt
bash local/run_local.sh     # generates sample data + starts uvicorn on :8080
```

In another shell:

```bash
curl localhost:8080/aws/lambda-microvms/runtime/v1/ready
curl -sS -XPOST localhost:8080/process \
  -H 'Content-Type: application/json' \
  -d '{"prefix":"local/data"}' | python3 -m json.tool
```

You'll get the stats JSON back, the Markdown report echoed to the server log, and
`local/out/data/{dump.parquet,report.md,stats.json}` on disk. The generated data injects schema
drift and duplicate rows so you can see those stats fire.

To exercise the **actual container image** locally instead: `MODE=docker bash local/run_local.sh`.

## Deploy — real AWS Lambda MicroVM

Prereqs: an S3 bucket for the code artifact, and an IAM **build role** (see `iam/`).

```bash
# 1. Point the scripts at your resources (set ARTIFACT_BUCKET before creating the role —
#    the permissions policy is templated on it).
export ARTIFACT_BUCKET=my-artifact-bucket
export BUILD_ROLE_ARN=arn:aws:iam::123456789012:role/MicrovmBuildRole
export OUTPUT_BUCKET=my-output-bucket          # optional; defaults to ARTIFACT_BUCKET

# 2. Create the build role. The permissions doc references ${ARTIFACT_BUCKET}; envsubst
#    fills it in so there's no ARN to hand-edit.
aws iam create-role --role-name MicrovmBuildRole \
  --assume-role-policy-document file://iam/build-role-trust.json
aws iam put-role-policy --role-name MicrovmBuildRole --policy-name build \
  --policy-document "$(envsubst < iam/build-role-permissions.json)"

# 3. Build image → run MicroVM → trigger a dump run → tear down.
bash scripts/build_image.sh     # zips, uploads, create-microvm-image, polls to CREATED
bash scripts/run_microvm.sh     # run-microvm, polls to RUNNING, saves id/endpoint to .microvm
bash scripts/trigger.sh         # auth token + POST /process against the real dump prefix
bash scripts/teardown.sh        # terminate-microvm

bash scripts/update_image.sh    # (later) ship new app code as a new image version
```

## File layout

```
app/            FastAPI app: config, storage (s3|local), Polars processing, report, server + hooks
sample_data/    Tiny CSVs bundled into the image for the /validate hook
Dockerfile      Built on public.ecr.aws/lambda/microvms:al2023-minimal
requirements.txt
iam/            Build-role trust + permissions policies
scripts/        build_image · run_microvm · trigger · update_image · teardown (+ shared config.sh)
local/          generate_sample_data.py + run_local.sh (zero-AWS demo)
```

## Production notes

- **Report sink**: the demo writes `report.md` to storage. Point `app/report.py` at SNS/Slack/SES
  for real notification.
- **Runtime S3 access**: the MicroVM reads the dump bucket and writes the output bucket using its
  execution identity — grant those `s3:GetObject`/`s3:PutObject` permissions separately from the
  build role. The local demo sidesteps this via the filesystem.
- **Sizing**: default baseline is 2 GB / 1 vCPU, bursting to 4×. Bump the image `memory` for very
  large dumps; Polars streaming can lower peak memory further.
- **Triggering**: `scripts/trigger.sh` is manual. In production, drive `run-microvm` + `/process`
  from EventBridge (e.g. on an S3 `manifest`/completion marker) via a small orchestrator Lambda.
- **Secrets**: any real webhook/API key should come from Secrets Manager at runtime, not a
  build-time env var baked into the snapshot.
