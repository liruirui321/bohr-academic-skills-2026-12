# Synthetic Walkthrough (`challenge-2dd1f64c` — Literature Screening & Smart Ranking)

> **Illustrative Only**: All candidate papers, scores, and fixture opinions below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-SCR-01"`, screening criteria (`include_terms: ["electrochemical", "faradaic efficiency"]`, `exclude_study_types: ["narrative review"]`, `year_min: 2020`), 4 raw candidate exports yielding 3 unique studies (1 duplicate export merged, 1 conflicting-opinion fixture escalated to `maybe`, 1 title-bait review excluded).

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/screen_and_rank_papers.py \
  --input-dir /input \
  --out /app/work/screening_analysis.json \
  --md-out /app/work/screening_report.md

python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/screening_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
