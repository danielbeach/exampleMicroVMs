"""Storage abstraction so the processor has one code path for S3 and local files.

``make_storage`` returns a :class:`Storage` scoped to a single dump location. Both
backends expose the same surface: ``list_csvs`` (per-file metadata + a Polars-scannable
``path``), ``storage_options`` (creds/region Polars needs to scan/sink cloud paths),
``sink_parquet`` (streaming consolidated Parquet write) and ``write_output`` (small
text artifacts — report.md, stats.json).

The processor scans lazily and collects with ``streaming=True`` so an 80+ GB dump never
has to fit in memory; ``path`` + ``storage_options`` are what let Polars read the CSVs
directly (from disk or S3) instead of us buffering whole objects into RAM.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import polars as pl

from .config import Config


@dataclass
class CsvSource:
    """One CSV in the dump. ``path`` is a Polars-scannable location (local path or
    ``s3://…`` URI); ``read`` stays for any byte-level caller but the profiler scans."""

    name: str  # display name, relative to the prefix/dir
    size_bytes: int
    path: str
    read: Callable[[], bytes]


class Storage:
    def list_csvs(self) -> list[CsvSource]:  # pragma: no cover - interface
        raise NotImplementedError

    def storage_options(self) -> dict[str, str] | None:  # pragma: no cover
        """Options Polars passes to its object-store backend when scanning/sinking."""
        return None

    def sink_parquet(self, name: str, frame: pl.LazyFrame) -> str:  # pragma: no cover
        raise NotImplementedError

    def write_output(self, name: str, data: bytes) -> str:  # pragma: no cover
        raise NotImplementedError

    def location(self) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class LocalStorage(Storage):
    def __init__(self, data_dir: str, output_dir: str):
        self._data_dir = Path(data_dir)
        self._output_dir = Path(output_dir)

    def list_csvs(self) -> list[CsvSource]:
        if not self._data_dir.is_dir():
            return []
        sources = []
        for path in sorted(self._data_dir.glob("*.csv")):
            sources.append(
                CsvSource(
                    name=path.name,
                    size_bytes=path.stat().st_size,
                    path=str(path),
                    read=lambda p=path: p.read_bytes(),
                )
            )
        return sources

    def sink_parquet(self, name: str, frame: pl.LazyFrame) -> str:
        self._output_dir.mkdir(parents=True, exist_ok=True)
        out = self._output_dir / name
        frame.sink_parquet(str(out))
        return str(out)

    def write_output(self, name: str, data: bytes) -> str:
        self._output_dir.mkdir(parents=True, exist_ok=True)
        out = self._output_dir / name
        out.write_bytes(data)
        return str(out)

    def location(self) -> str:
        return str(self._data_dir)


class S3Storage(Storage):
    def __init__(self, bucket: str, prefix: str, output_bucket: str,
                 output_prefix: str, region: str):
        import boto3  # imported lazily so local mode needs no AWS deps at import time

        self._session = boto3.Session()
        self._s3 = self._session.client("s3", region_name=region)
        self._bucket = bucket
        self._prefix = prefix.lstrip("/")
        self._output_bucket = output_bucket
        self._output_prefix = output_prefix.strip("/")
        self._region = region

    def list_csvs(self) -> list[CsvSource]:
        paginator = self._s3.get_paginator("list_objects_v2")
        sources = []
        for page in paginator.paginate(Bucket=self._bucket, Prefix=self._prefix):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                if not key.lower().endswith(".csv"):
                    continue
                sources.append(
                    CsvSource(
                        name=key[len(self._prefix):].lstrip("/") or key,
                        size_bytes=obj["Size"],
                        path=f"s3://{self._bucket}/{key}",
                        read=lambda k=key: self._s3.get_object(
                            Bucket=self._bucket, Key=k
                        )["Body"].read(),
                    )
                )
        return sources

    def storage_options(self) -> dict[str, str] | None:
        """Hand Polars the execution role's frozen credentials so its object-store
        backend reads S3 with the same identity boto3 uses (the MicroVM's role)."""
        opts: dict[str, str] = {"aws_region": self._region}
        creds = self._session.get_credentials()
        if creds is not None:
            frozen = creds.get_frozen_credentials()
            opts["aws_access_key_id"] = frozen.access_key
            opts["aws_secret_access_key"] = frozen.secret_key
            if frozen.token:
                opts["aws_session_token"] = frozen.token
        return opts

    def sink_parquet(self, name: str, frame: pl.LazyFrame) -> str:
        """Stream the deduplicated frame to a local temp file (bounded memory, spills
        to disk), then multipart-upload it to S3 — avoids buffering the whole result."""
        key = f"{self._output_prefix}/{name}" if self._output_prefix else name
        tmp = tempfile.NamedTemporaryFile(suffix=".parquet", delete=False)
        tmp.close()
        try:
            frame.sink_parquet(tmp.name)
            self._s3.upload_file(tmp.name, self._output_bucket, key)
        finally:
            os.unlink(tmp.name)
        return f"s3://{self._output_bucket}/{key}"

    def write_output(self, name: str, data: bytes) -> str:
        key = f"{self._output_prefix}/{name}" if self._output_prefix else name
        self._s3.put_object(Bucket=self._output_bucket, Key=key, Body=data)
        return f"s3://{self._output_bucket}/{key}"

    def location(self) -> str:
        return f"s3://{self._bucket}/{self._prefix}"


def make_storage(config: Config, bucket: str | None, prefix: str) -> Storage:
    """Build a Storage for one dump. In local mode ``prefix`` is a directory path."""
    if config.data_source == "local":
        data_dir = prefix or config.local_data_dir
        # Nest output under the dump date so re-runs of different dumps don't collide.
        out_dir = os.path.join(config.local_output_dir, Path(data_dir).name)
        return LocalStorage(data_dir=data_dir, output_dir=out_dir)

    output_bucket = config.output_bucket or bucket
    output_prefix = f"{config.output_prefix.strip('/')}/{prefix.strip('/')}"
    return S3Storage(
        bucket=bucket,
        prefix=prefix,
        output_bucket=output_bucket,
        output_prefix=output_prefix,
        region=config.aws_region,
    )
