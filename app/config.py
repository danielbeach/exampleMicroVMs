"""Configuration for the MicroVM data-dump processor.

All settings are environment-driven. On a real Lambda MicroVM these are baked into
the image at build time via the ``environmentVariables`` field (max 50). For the
local demo they come from your shell / ``local/run_local.sh``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

# Default dump location if a request omits bucket/prefix. Override per-request in the
# POST body, or per-deploy via env. Placeholders — point these at your own bucket/path.
DEFAULT_BUCKET = "your-artifact-bucket"
DEFAULT_PREFIX = "dumps/YYYY-MM-DD/"


@dataclass(frozen=True)
class Config:
    # "s3" reads from Amazon S3 via boto3; "local" reads from the filesystem.
    data_source: str
    aws_region: str
    # Where processed output (consolidated Parquet + stats.json) is written.
    output_bucket: str | None
    output_prefix: str
    # Local demo roots.
    local_data_dir: str
    local_output_dir: str
    # Also echo the human-readable report to stdout (shows up in CloudWatch logs).
    echo_report: bool


def load_config() -> Config:
    return Config(
        data_source=os.getenv("DATA_SOURCE", "s3").lower(),
        aws_region=os.getenv("AWS_REGION", "us-east-1"),
        output_bucket=os.getenv("OUTPUT_BUCKET") or None,
        output_prefix=os.getenv("OUTPUT_PREFIX", "processed/"),
        local_data_dir=os.getenv("LOCAL_DATA_DIR", "local/data"),
        local_output_dir=os.getenv("LOCAL_OUTPUT_DIR", "local/out"),
        echo_report=os.getenv("ECHO_REPORT", "true").lower() in ("1", "true", "yes"),
    )
