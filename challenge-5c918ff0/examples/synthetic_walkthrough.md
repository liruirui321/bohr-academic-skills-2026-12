# Synthetic Walkthrough (`challenge-5c918ff0` — Multi-Database Federated Search)

> **Illustrative Only**: All identifiers, databases, and records below are 100% synthetic.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-MDB-01"`, containing 3 synthetic database batches + 1 local incremental import:
  - `crossref_local` (`offline_snapshot_only`): 2 records (`CR-1` with DOI `10.9999/syn.m1`, `CR-2` with `10.9999/syn.m2`)
  - `europepmc_local` (`offline_snapshot_only`): 1 duplicate of `10.9999/syn.m1` with conflicting year + 1 unique `EPMC-2`
  - `pubmed_local` (`rate_limited`): 0 records returned due to rate limit
- Total raw = 4, duplicates merged = 1, merged unique = 3.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/merge_multidb.py \
  --input-dir /input \
  --out /app/work/multidb_merge.json \
  --md-out /app/work/multidb_report.md

python3 -B /skills/weekly-skill/scripts/validate_multidb_output.py \
  --case-json /input/case.json \
  --merge-json /app/work/multidb_merge.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
