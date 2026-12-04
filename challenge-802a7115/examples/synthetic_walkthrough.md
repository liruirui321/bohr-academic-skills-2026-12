# Synthetic Walkthrough (`challenge-802a7115` — Cross-Language Literature Search)

> **Illustrative Only**: All identifiers, titles, DOIs, and queries below are 100% synthetic and do not represent any official test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-XLING-01"`, containing 3 synthetic works represented by 6 views:
  - `W1`: Portuguese `original_body` (`V1`, `body_language="pt"`) + `publisher_full_translation` (`V2`, `body_language="en"`)
  - `W2`: English `original_body` (`V3`, `body_language="en"`) + `exact_duplicate` (`V4`, `body_language="en"`)
  - `W3`: `english_abstract_only` (`V5`, `body_language="pt"`, `full_body_accessible=false`) + `exact_duplicate` (`V6`)

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/analyze_crosslingual.py \
  --input-dir /input \
  --out /app/work/crosslingual_analysis.json \
  --md-out /app/work/crosslingual_report.md

python3 -B /skills/weekly-skill/scripts/validate_crosslingual_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/crosslingual_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
