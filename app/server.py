"""FastAPI app that runs inside the Lambda MicroVM.

Lambda starts this app during image build, waits for the /ready hook to return 200,
then snapshots the fully-initialized process. Each MicroVM resumes from that snapshot,
so Polars is already imported and warm. An external caller triggers a dump run by
POSTing to /process.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Response
from pydantic import BaseModel

from .config import DEFAULT_BUCKET, DEFAULT_PREFIX, load_config
from .processing import profile_dump
from .report import deliver_report
from .storage import LocalStorage, make_storage

app = FastAPI(title="MicroVM Customer Dump Processor")

# Bundled with the image; used by the /validate hook to exercise the full pipeline
# during build so the snapshot is warmed against a realistic payload.
SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"

# If this module imported, Polars/boto3 are loaded and the app is constructed — that is
# exactly the "initialized" state Lambda wants to snapshot. The 503 branch below stays as
# a defensive signal for any future async warmup.
_READY = True


class ProcessRequest(BaseModel):
    # In s3 mode these locate the dump; in local mode `prefix` is a directory path.
    bucket: str | None = None
    prefix: str | None = None


def _run(bucket: str | None, prefix: str | None) -> dict:
    config = load_config()
    bucket = bucket or DEFAULT_BUCKET
    prefix = prefix if prefix is not None else DEFAULT_PREFIX
    storage = make_storage(config, bucket, prefix)
    stats = profile_dump(storage)
    outputs = deliver_report(storage, stats, echo=config.echo_report)
    return {"stats": stats, "outputs": outputs}


def _run_local(data_dir: str) -> dict:
    """Force a local-filesystem run (used by the /validate build hook)."""
    config = load_config()
    out_dir = str(Path(config.local_output_dir) / "validate")
    storage = LocalStorage(data_dir=data_dir, output_dir=out_dir)
    stats = profile_dump(storage)
    deliver_report(storage, stats, echo=config.echo_report)
    return stats


# ---- Lambda MicroVM lifecycle hooks -----------------------------------------

@app.get("/aws/lambda-microvms/runtime/v1/ready")
def ready(response: Response):
    """Build hook: 503 until the app is initialized, then 200 so Lambda snapshots."""
    if not _READY:
        response.status_code = 503
        return {"ready": False}
    return {"ready": True}


@app.get("/aws/lambda-microvms/runtime/v1/validate")
def validate(response: Response):
    """Validation hook: run the full pipeline over the bundled sample (dry-run).

    Also warms the snapshot by touching real code paths, which helps startup latency.
    """
    try:
        _run_local(str(SAMPLE_DIR))
    except Exception as exc:  # noqa: BLE001 - report failure to the build
        response.status_code = 503
        return {"validated": False, "error": str(exc)}
    return {"validated": True}


# ---- Application endpoints ---------------------------------------------------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/process")
def process(req: ProcessRequest):
    """Load the whole dump, compute dump-wide stats, write report + Parquet back."""
    return _run(bucket=req.bucket, prefix=req.prefix)
