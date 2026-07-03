# Customer Data Dump Report
Location: `/Users/danielbeach/code/exampleMicroVMs/sample_data`

## Summary
- Files: **2**  (0.00 MB total)
- Total rows: **8**
- Duplicate rows: **1** (unique: 7)
- Columns (union): **4**
- Date span (`event_date`): **2026-06-01 00:00:00 → 2026-06-06 00:00:00**

## Per-customer (`customer_id`)
- Distinct customers: **3**
  - `C002`: 3 rows
  - `C001`: 3 rows
  - `C003`: 2 rows

## Schema drift
- ⚠️ 1 file(s) diverge from the union schema:
  - `part-002.csv`: missing [category]

## Columns
- `customer_id` (String): nulls=0 (0.0%), distinct=3
- `event_date` (String): nulls=0 (0.0%), distinct=6
- `amount` (Float64): nulls=1 (12.5%), distinct=7, min=12.25, max=999.99, mean=228.2629
- `category` (String): nulls=3 (37.5%), distinct=4

## Per-file
- `part-001.csv`: 5 rows, 193 bytes
- `part-002.csv`: 3 rows, 92 bytes

Consolidated output: `local/out/validate/dump.parquet`