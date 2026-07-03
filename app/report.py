"""Build the business-facing report and persist it alongside the processed data.

For this demo the "notification" is simply a report log written back to storage
(S3 in the real path, the local out dir in the demo) plus stats.json. Swapping this
for Slack/SES later is a one-function change.
"""
from __future__ import annotations

import json
from typing import Any


def build_report(stats: dict[str, Any]) -> str:
    """Render the dump-wide stats as a readable Markdown report."""
    lines: list[str] = []
    add = lines.append

    add(f"# Customer Data Dump Report")
    add(f"Location: `{stats.get('location')}`")

    if stats.get("file_count", 0) == 0:
        add("")
        add(f"**No CSV files found.** {stats.get('error', '')}".strip())
        return "\n".join(lines)

    mb = stats["total_bytes"] / (1024 * 1024)
    add("")
    add("## Summary")
    add(f"- Files: **{stats['file_count']}**  ({mb:.2f} MB total)")
    add(f"- Total rows: **{stats['total_rows']:,}**")
    add(
        f"- Duplicate rows: **{stats['duplicate_rows']:,}** "
        f"(unique: {stats['unique_rows']:,})"
    )
    add(f"- Columns (union): **{len(stats['union_columns'])}**")

    span = stats.get("date_span")
    if span:
        add(f"- Date span (`{span['column']}`): **{span['min']} → {span['max']}**")

    pc = stats.get("per_customer")
    if pc:
        add("")
        add(f"## Per-customer (`{pc['column']}`)")
        add(f"- Distinct customers: **{pc['distinct_customers']}**")
        for row in pc["top"][:10]:
            cust = row[pc["column"]]
            add(f"  - `{cust}`: {row['rows']:,} rows")

    drift = stats.get("schema_drift") or []
    add("")
    add("## Schema drift")
    if not drift:
        add("- None — all files share the same columns. ✅")
    else:
        add(f"- ⚠️ {len(drift)} file(s) diverge from the union schema:")
        for d in drift:
            miss = ", ".join(d["missing"]) or "—"
            add(f"  - `{d['file']}`: missing [{miss}]")

    add("")
    add("## Columns")
    for prof in stats["column_profiles"]:
        extra = ""
        if "mean" in prof:
            extra = f", min={prof['min']}, max={prof['max']}, mean={prof['mean']}"
        add(
            f"- `{prof['name']}` ({prof['dtype']}): "
            f"nulls={prof['null_count']} ({prof['null_rate']:.1%}), "
            f"distinct={prof['distinct']}{extra}"
        )

    add("")
    add("## Per-file")
    for pf in stats["per_file"]:
        add(f"- `{pf['name']}`: {pf['rows']:,} rows, {pf['size_bytes']:,} bytes")

    add("")
    add(f"Consolidated output: `{stats.get('consolidated_parquet')}`")
    return "\n".join(lines)


def deliver_report(storage, stats: dict[str, Any], echo: bool = True) -> dict[str, str]:
    """Write the Markdown report + stats.json through storage; optionally echo to logs."""
    report_md = build_report(stats)
    report_uri = storage.write_output("report.md", report_md.encode("utf-8"))
    stats_uri = storage.write_output(
        "stats.json", json.dumps(stats, indent=2, default=str).encode("utf-8")
    )
    if echo:
        print("\n" + report_md + "\n", flush=True)
    return {"report": report_uri, "stats": stats_uri}
