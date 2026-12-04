# Synthetic Walkthrough (`challenge-5b90f5e9` — Systematic Search & Screening)

> **Illustrative Only**: All identifiers, records, and reviewer fixtures below are 100% synthetic.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-SCR-01"`, `criteria_version="v1.0"`, containing 4 raw records (including 1 duplicate export `REC-01B` of `REC-01` -> raw 4, deduplicated 3) and 1 synthetic conflicting reviewer opinion fixture on `REC-03`.
  - `REC-01`: meets all inclusion criteria -> `include` (`INC_MEETS_ALL_CRITERIA`)
  - `REC-02`: animal-only assay outside clinical cohort -> `exclude` (`EXC_WRONG_POPULATION`)
  - `REC-03`: missing abstract + reviewer disagreement -> `uncertain_needs_human_review` (`UNC_INSUFFICIENT_ABSTRACT_NEEDS_FULLTEXT`)

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/audit_screening.py \
  --input-dir /input \
  --out /app/work/screening_audit.json \
  --md-out /app/work/screening_report.md

python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/screening_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
