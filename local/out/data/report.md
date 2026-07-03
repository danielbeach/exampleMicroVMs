# Customer Data Dump Report
Location: `local/data`

## Summary
- Files: **3**  (0.04 MB total)
- Total rows: **1,215**
- Duplicate rows: **15** (unique: 1,200)
- Columns (union): **5**
- Date span (`event_date`): **2026-06-01 00:00:00 → 2026-06-30 00:00:00**

## Per-customer (`customer_id`)
- Distinct customers: **7**
  - `C005`: 180 rows
  - `C004`: 178 rows
  - `C007`: 175 rows
  - `C006`: 174 rows
  - `C003`: 172 rows
  - `C001`: 170 rows
  - `C002`: 166 rows

## Schema drift
- ⚠️ 2 file(s) diverge from the union schema:
  - `part-001.csv`: missing [channel]
  - `part-002.csv`: missing [category, channel]

## Columns
- `customer_id` (String): nulls=0 (0.0%), distinct=7
- `event_date` (String): nulls=0 (0.0%), distinct=30
- `amount` (Float64): nulls=0 (0.0%), distinct=1192, min=5.67, max=998.98, mean=508.4199
- `category` (String): nulls=400 (32.9%), distinct=6
- `channel` (String): nulls=915 (75.3%), distinct=4

## Per-file
- `part-001.csv`: 515 rows, 16,633 bytes
- `part-002.csv`: 400 rows, 9,603 bytes
- `part-003.csv`: 300 rows, 11,327 bytes

Consolidated output: `local/out/data/dump.parquet`