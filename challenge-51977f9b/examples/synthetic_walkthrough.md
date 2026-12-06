# Synthetic Walkthrough (`challenge-51977f9b` — Systematic Literature Review)

> **Illustrative Only**: All identifiers, records, and screening counts below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-SR-01"`, containing 5 raw bibliographic records (`REC-01`..`REC-04` + 1 DOI duplicate `REC-01-DUP`):
  - `duplicates_removed = 1`, `screened_title_abstract = 4`
  - `excluded_title_abstract = 1` (`REC-03`, violated `E_OUTSIDE_TIME_WINDOW`)
  - `fulltext_assessed = 3`, `excluded_fulltext = 1` (`REC-04`, violated `E_UNAVAILABLE_FULLTEXT`)
  - `included_count = 2` (`REC-01`, `REC-02`), evaluated across explicit quality dimensions.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/audit_systematic_review.py \
  --input-dir /input \
  --out /app/work/sr_audit.json \
  --md-out /app/work/sr_report.md

python3 -B /skills/weekly-skill/scripts/validate_sr_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/sr_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
