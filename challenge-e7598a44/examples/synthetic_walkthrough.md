# Synthetic Walkthrough (`challenge-e7598a44` — Question-Driven Iterative Search)

> **Illustrative Only**: All questions, subquestions, and papers below are 100% synthetic.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-QDS-01"`, decomposing 1 complex research question into 2 subquestions (`SQ-1`, `SQ-2`):
  - `SQ-1` (supported by `P1`)
  - `SQ-2` (unsupported in finite snapshot -> flagged `unsupported_in_snapshot` + `snapshot_boundary_reached`)
- Round `R2` returns 0 new hits -> `is_diminishing_return: true`.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/plan_and_audit_search.py \
  --input-dir /input \
  --out /app/work/question_search_audit.json \
  --md-out /app/work/question_search_report.md

python3 -B /skills/weekly-skill/scripts/validate_question_search.py \
  --case-json /input/case.json \
  --audit-json /app/work/question_search_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
