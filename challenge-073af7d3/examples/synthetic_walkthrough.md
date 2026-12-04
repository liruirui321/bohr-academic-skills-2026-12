# Synthetic Walkthrough (`challenge-073af7d3` — Research Frontier & Trend Analysis)

> **Illustrative Only**: All years, topics, and records below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-TREND-01"`, containing 5 raw synthetic records across 2021–2024 (including 1 duplicate -> 4 deduplicated records, 1 preprint, 0 unknown-year).
- Demonstrates small-sample fluctuation warnings (`count < 5`), `terminology_drift` vs. `emerging`, multi-criteria representative works, and exclusion-backed research gaps.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/analyze_research_trends.py \
  --input-dir /input \
  --out /app/work/trend_analysis.json \
  --md-out /app/work/trend_report.md

python3 -B /skills/weekly-skill/scripts/validate_trend_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/trend_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
