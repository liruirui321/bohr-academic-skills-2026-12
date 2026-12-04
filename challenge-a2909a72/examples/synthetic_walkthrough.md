# Synthetic Walkthrough (`challenge-a2909a72` — Academic Literature Search)

> **Illustrative Only**: All queries, facets, DOIs, and candidate records below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-SCH-01"`, research question with two facets (`["solid electrolyte", "garnet"]` and `["interfacial resistance", "dendrite"]`), two query rounds (`R1` Crossref, `R2` EuropePMC with a duplicate and a year conflict), and one `incremental_import_states` entry (`IMP1`).

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/plan_and_align_search.py \
  --input-dir /input \
  --out /app/work/search_analysis.json \
  --md-out /app/work/search_report.md

python3 -B /skills/weekly-skill/scripts/validate_search_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/search_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
