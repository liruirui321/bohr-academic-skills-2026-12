# Synthetic Walkthrough (`challenge-bace1c46` — Literature Quality Appraisal)

> **Illustrative Only**: All study titles, document IDs, and appraisal rows below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-QA-01"`, containing 2 synthetic records:
  - `DOC-SYN-1`: Full-text RCT report (Methods, sample flow, blinded outcome assessment, statistical CIs present -> `text_availability="full_text"`).
  - `DOC-SYN-2`: Crossref/EuropePMC `abstract_only` record (`text_availability="abstract_only"`), added via `incremental_import_states`.
- Step 1 runs `inventory_and_assess_corpus.py`, separating `incremental_import_states` from query rounds and marking `DOC-SYN-2` as `abstract_only`.
- Step 2–4 appraises all 4 dimension groups for both papers, grounding `DOC-SYN-1` judgments to section/sentence excerpts (`overall_grade="high"`), while strictly abstaining (`rob_status="insufficient_evidence"`, `overall_grade="cannot_determine"`) on `DOC-SYN-2` full-text domains.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/inventory_and_assess_corpus.py \
  --input-dir /input --out /app/work/quality_inventory.json --md-out /app/work/quality_inventory.md

python3 -B /skills/weekly-skill/scripts/validate_quality_output.py \
  --case-json /input/case.json --inventory-json /app/work/quality_inventory.json \
  --out-dir /app/output --out /app/work/validation_report.json
```
