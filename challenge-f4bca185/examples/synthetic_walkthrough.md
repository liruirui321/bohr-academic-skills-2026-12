# Synthetic Walkthrough (`challenge-f4bca185` — Literature Data Cleaning & Standardization)

> **Illustrative Only**: All rows, materials, and measurements below are 100% synthetic and do not represent any official hidden case.

## 1. Synthetic Input Layout
- `/input/extracted_rows.csv`: 5 synthetic rows including temperature format differences (`25 °C` vs `298.15 K`), 1 duplicate extraction, 1 missing cell (`NR`), 1 unknown unit (`FOO_UNIT`), and 1 scientific conflict under identical conditions.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/clean_literature_data.py \
  --input-dir /input \
  --out-json /app/work/cleaned_bundle.json \
  --out-csv /app/output/cleaned_data.csv \
  --md-out /app/work/cleaning_report.md

python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json \
  --cleaned-bundle /app/work/cleaned_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
