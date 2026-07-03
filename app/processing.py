"""Dump-wide profiling with Polars — lazy + streaming.

The whole point of running this in one MicroVM (rather than fanning out a Lambda per
file) is that these stats span the *entire* dump: total rows across files, schema drift
between files, duplicate rows across the whole set, the global date span, and
per-customer totals. That needs every file in one process — but NOT in memory at once.

So we ``scan_csv`` each file into a ``LazyFrame``, ``concat`` them lazily, and drive every
aggregation through ``collect(streaming=True)`` (and ``sink_parquet`` for the consolidated
output). Polars streams the data through in bounded-memory chunks and spills to disk,
so an 80+ GB dump runs on a small VM instead of OOM-killing it.
"""
from __future__ import annotations

from typing import Any

import polars as pl

from .storage import Storage

# Column names we treat as the customer identifier, in priority order.
CUSTOMER_COLUMN_CANDIDATES = ("customer_id", "customerid", "customer", "account_id")
# Column-name substrings that hint at a date/timestamp column for span detection.
DATE_COLUMN_HINTS = ("date", "timestamp", "_ts", "time")
# Per-file rows scanned to infer dtypes. Bounded (not None) so lazy schema resolution
# doesn't read entire multi-hundred-MB files just to type their columns.
INFER_SCHEMA_ROWS = 10_000
# Marker column we tag onto each frame so one streaming pass yields per-file row counts.
SOURCE_COL = "__source_file"


def _collect(frame: pl.LazyFrame) -> pl.DataFrame:
    """Single place that pins the streaming engine for every aggregation pass."""
    return frame.collect(streaming=True)


def _pick_customer_column(columns: list[str]) -> str | None:
    lower = {c.lower(): c for c in columns}
    for cand in CUSTOMER_COLUMN_CANDIDATES:
        if cand in lower:
            return lower[cand]
    return None


def _pick_date_column(columns: list[str]) -> str | None:
    for col in columns:
        low = col.lower()
        if any(h in low for h in DATE_COLUMN_HINTS):
            return col
    return None


def _date_span(combined: pl.LazyFrame, col: str, dtype: pl.DataType) -> dict[str, Any] | None:
    expr = pl.col(col)
    if dtype == pl.Utf8:
        expr = expr.str.strptime(pl.Datetime, strict=False)
    elif not dtype.is_temporal():
        return None
    row = _collect(combined.select(expr.min().alias("min"), expr.max().alias("max")))
    lo, hi = row["min"][0], row["max"][0]
    if lo is None or hi is None:
        return None
    return {"column": col, "min": str(lo), "max": str(hi)}


def _column_profiles(stats: pl.DataFrame, schema: pl.Schema, cols: list[str],
                     total_rows: int) -> list[dict[str, Any]]:
    profiles = []
    for col in cols:
        nulls = int(stats[f"{col}__nulls"][0])
        prof: dict[str, Any] = {
            "name": col,
            "dtype": str(schema[col]),
            "null_count": nulls,
            "null_rate": round(nulls / total_rows, 4) if total_rows else 0.0,
            "distinct": int(stats[f"{col}__distinct"][0]),
        }
        if schema[col].is_numeric():
            mn = stats[f"{col}__min"][0]
            if mn is not None:
                prof["min"] = float(mn)
                prof["max"] = float(stats[f"{col}__max"][0])
                prof["mean"] = round(float(stats[f"{col}__mean"][0]), 4)
        profiles.append(prof)
    return profiles


def profile_dump(storage: Storage) -> dict[str, Any]:
    """Scan every CSV in the dump lazily and compute dump-wide metadata + stats.

    Streams a consolidated, deduplicated ``dump.parquet`` back through ``storage`` and
    returns a JSON-serializable stats dict (also used to build the human-readable report).
    """
    sources = storage.list_csvs()
    if not sources:
        return {
            "location": storage.location(),
            "file_count": 0,
            "error": "no CSV files found at dump location",
        }

    opts = storage.storage_options()

    # One lazy scan per file. collect_schema() reads only the header + INFER_SCHEMA_ROWS,
    # so per-file column lists (for schema drift) are cheap — no full-file reads here.
    lazy_frames: list[pl.LazyFrame] = []
    per_file: list[dict[str, Any]] = []
    all_columns: list[str] = []  # preserves first-seen order across files
    for src in sources:
        lf = pl.scan_csv(src.path, infer_schema_length=INFER_SCHEMA_ROWS,
                         storage_options=opts)
        cols = lf.collect_schema().names()
        lazy_frames.append(lf.with_columns(pl.lit(src.name).alias(SOURCE_COL)))
        per_file.append({"name": src.name, "size_bytes": src.size_bytes, "columns": cols})
        for c in cols:
            if c not in all_columns:
                all_columns.append(c)

    # Schema drift: which files are missing a union column (or add an extra one).
    union = set(all_columns)
    drift = []
    for pf in per_file:
        cols = set(pf["columns"])
        missing = sorted(union - cols)
        extra = sorted(cols - union)  # always empty vs union, kept for symmetry
        if missing or extra:
            drift.append({"file": pf["name"], "missing": missing, "extra": extra})

    # Combine lazily. how="diagonal_relaxed" aligns differing schemas, filling absent
    # columns with nulls and casting to a supertype — exactly what we want for drift.
    combined = pl.concat(lazy_frames, how="diagonal_relaxed")
    schema = combined.collect_schema()

    # Pass 1: per-file row counts (also gives total). One streaming group-by.
    rows_df = _collect(
        combined.group_by(SOURCE_COL).agg(pl.len().alias("rows"))
    )
    rows_by_file = dict(zip(rows_df[SOURCE_COL].to_list(), rows_df["rows"].to_list()))
    for pf in per_file:
        pf["rows"] = int(rows_by_file.get(pf["name"], 0))
    total_rows = int(rows_df["rows"].sum()) if rows_df.height else 0

    data_cols = all_columns  # union columns, excludes the SOURCE_COL marker
    dedup = combined.select(data_cols).unique()

    # Pass 2: every per-column stat in one streaming select (1-row result).
    exprs = []
    for col in data_cols:
        exprs.append(pl.col(col).null_count().alias(f"{col}__nulls"))
        # approx_n_unique (HyperLogLog) keeps this bounded — exact n_unique would build one
        # hash set per column (hundreds of them) and OOM on a multi-hundred-million-row dump.
        exprs.append(pl.col(col).approx_n_unique().alias(f"{col}__distinct"))
        if schema[col].is_numeric():
            exprs.append(pl.col(col).min().alias(f"{col}__min"))
            exprs.append(pl.col(col).max().alias(f"{col}__max"))
            exprs.append(pl.col(col).mean().alias(f"{col}__mean"))
    stats_row = _collect(combined.select(exprs))
    column_profiles = _column_profiles(stats_row, schema, data_cols, total_rows)

    # Pass 4: per-customer totals (top 20).
    customer_col = _pick_customer_column(data_cols)
    per_customer = None
    if customer_col is not None:
        grouped = _collect(
            combined.group_by(customer_col).agg(pl.len().alias("rows"))
            .sort("rows", descending=True)
        )
        per_customer = {
            "column": customer_col,
            "distinct_customers": grouped.height,
            "top": grouped.head(20).to_dicts(),
        }

    # Pass 5: global date span.
    date_col = _pick_date_column(data_cols)
    date_span = _date_span(combined, date_col, schema[date_col]) if date_col else None

    # The "processing" deliverable: one consolidated, deduplicated Parquet, streamed out.
    # This is the single exact full-row unique pass (the streaming engine spills to disk).
    parquet_uri = storage.sink_parquet("dump.parquet", dedup)

    # Duplicates = total - unique. Derive unique by counting the just-written Parquet
    # (small, columnar, cheap) rather than a second full-row unique pass over the CSVs.
    unique_rows = (
        int(_collect(pl.scan_parquet(parquet_uri, storage_options=opts)
                     .select(pl.len().alias("n")))["n"][0])
        if total_rows else 0
    )
    duplicate_rows = total_rows - unique_rows

    return {
        "location": storage.location(),
        "file_count": len(sources),
        "total_bytes": sum(s.size_bytes for s in sources),
        "total_rows": total_rows,
        "duplicate_rows": duplicate_rows,
        "unique_rows": unique_rows,
        "union_columns": all_columns,
        "schema_drift": drift,
        "column_profiles": column_profiles,
        "date_span": date_span,
        "per_customer": per_customer,
        "per_file": per_file,
        "consolidated_parquet": parquet_uri,
    }
