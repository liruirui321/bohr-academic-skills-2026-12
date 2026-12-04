# Synthetic Walkthrough (`challenge-1e85736f` — Literature Discovery & Tracking)

> **Illustrative Only**: All subscription IDs, DOIs, arXiv IDs, and records below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-TRK-01"`, subscription `SUB-01` (`2025-03-01` to `2025-03-15` UTC), prior snapshot containing `TRK-01` (`arXiv:2502.00001v1`) and `TRK-02` (`10.9999/syn.trk.2`).
- Current batch + Crossref/EuropePMC local payloads + `incremental_import_states`:
  - `TRK-01` upgraded to journal DOI `10.9999/syn.trk.1` -> `version_update`
  - `TRK-02` duplicated in feed -> `duplicate_suppressed`
  - `TRK-03` newly published `2025-03-10` -> `new_discovery`
  - `TRK-04` published `2023-05-01`, indexed `2025-03-05` -> `delayed_ingest_backfill`
  - `TRK-05` flagged `retracted` -> `retraction_or_erratum`

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/track_literature_updates.py \
  --input-dir /input \
  --out /app/work/tracking_analysis.json \
  --md-out /app/work/tracking_report.md

python3 -B /skills/weekly-skill/scripts/validate_tracking_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/tracking_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
