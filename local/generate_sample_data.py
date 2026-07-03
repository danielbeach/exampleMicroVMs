"""Generate a fake customer data dump for the local demo.

Writes several CSVs into local/data/ that mimic a real dump, with:
  - a customer_id column (drives per-customer stats),
  - an event_date column (drives the date-span stat),
  - deliberate schema drift (one file lacks a column, one adds an extra),
  - deliberate duplicate rows (drives the dedupe stat).

No external deps — stdlib only. Deterministic (fixed seed) so verification is stable.
"""
from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data"
CUSTOMERS = [f"C{n:03d}" for n in range(1, 8)]
CATEGORIES = ["groceries", "fuel", "electronics", "dining", "travel"]
START = date(2026, 6, 1)


def _rows(rng: random.Random, n: int, with_category: bool, with_channel: bool):
    for _ in range(n):
        row = {
            "customer_id": rng.choice(CUSTOMERS),
            "event_date": (START + timedelta(days=rng.randint(0, 29))).isoformat(),
            "amount": f"{rng.uniform(5, 999):.2f}",
        }
        if with_category:
            row["category"] = rng.choice(CATEGORIES)
        if with_channel:
            row["channel"] = rng.choice(["web", "mobile", "store"])
        yield row


def _write(path: Path, rows: list[dict]):
    fields = list(rows[0].keys())
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    # part-001: baseline schema (customer_id, event_date, amount, category).
    p1 = list(_rows(rng, 500, with_category=True, with_channel=False))
    # Inject exact duplicate rows.
    p1 += p1[:15]
    _write(OUT / "part-001.csv", p1)

    # part-002: DRIFT — missing `category`.
    p2 = list(_rows(rng, 400, with_category=False, with_channel=False))
    _write(OUT / "part-002.csv", p2)

    # part-003: DRIFT — adds an extra `channel` column.
    p3 = list(_rows(rng, 300, with_category=True, with_channel=True))
    _write(OUT / "part-003.csv", p3)

    total = len(p1) + len(p2) + len(p3)
    print(f"Wrote 3 CSVs to {OUT} ({total} rows total, 15 duplicates injected).")


if __name__ == "__main__":
    main()
