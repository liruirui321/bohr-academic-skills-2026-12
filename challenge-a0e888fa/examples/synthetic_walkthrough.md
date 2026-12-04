# Synthetic Walkthrough (`challenge-a0e888fa` — Scientific Data Cleaning & Quality Audit)

> **Illustrative Only**: All table filenames, sample IDs, and values below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-CLN-01"`, containing a data dictionary (`conc` target unit `mg/L`, QC range `0..500`), primary key `sample_id`, and `/input/raw_assay.csv` encoded with UTF-8 BOM, unicode minus (`−999`), inline mixed unit (`2000 ug/L`), `<LOD`, true `0`, and a case/space near-duplicate (`s 02` vs `S-02`).
- Step 1 runs `profile_and_clean.py`, decoding BOM safely, removing 1 normalized-key duplicate, classifying `-999` as `missing_unreported` (cleared without mean/zero imputation), preserving `<LOD` and `0.0` distinctly, converting `2000 ug/L -> 2.0 mg/L`, writing `cleaned_raw_assay.csv`, and verifying `raw_rows (5) - duplicates_removed (1) == cleaned_rows (4)`.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/profile_and_clean.py \
  --input-dir /input --work-dir /app/work --out-dir /app/output \
  --out /app/work/cleaning_audit.json --md-out /app/work/cleaning_report.md

python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json --audit-json /app/work/cleaning_audit.json \
  --out-dir /app/output --out /app/work/validation_report.json
```
