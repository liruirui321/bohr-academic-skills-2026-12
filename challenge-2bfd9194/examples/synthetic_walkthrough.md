# Synthetic Walkthrough (`challenge-2bfd9194` — Research Library & File Manager)

> **Illustrative Only**: All filenames, hashes, version notes, and directory structures below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-LIB-01"`, with administrative version notes linking `draft_v1.txt` and `final_v2.txt`, an alias file `copy_alias.txt` byte-identical to `final_v2.txt`, and an empty corrupted placeholder `corrupt_empty.txt`.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/manage_research_library.py \
  --input-dir /input \
  --materialize-dir /app/work/organized_library \
  --out /app/work/library_analysis.json \
  --md-out /app/work/library_report.md

python3 -B /skills/weekly-skill/scripts/validate_library_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/library_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
