# Synthetic Walkthrough (`challenge-666fefb0` — Literature & Material Auto-Classifier)

> **Illustrative Only**: All categories, tags, filenames, and hashes below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-CLS-01"`, topic rules (`electrochemistry`, `catalysis`), 1 preprint + 1 published version of the same paper, 1 exact alias duplicate, and 1 zero-byte corrupted file.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/classify_and_organize.py \
  --input-dir /input \
  --materialize-dir /app/work/classified_library \
  --out /app/work/classification_analysis.json \
  --md-out /app/work/classification_report.md

python3 -B /skills/weekly-skill/scripts/validate_classification_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/classification_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
