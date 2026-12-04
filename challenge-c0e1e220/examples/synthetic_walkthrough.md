# Synthetic Walkthrough (`challenge-c0e1e220` — Statistical Analysis & Result Interpretation)

> **Illustrative Only**: All table names, groups, and statistics below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-STAT-01"`, with `/input/assay.sqlite` containing 3 treatment arms (`Ctrl`, `LowDose`, `HighDose`, `n=8` each) and 2 continuous biomarkers (`response_uM`, `baseline_uM`) plus 1 duplicate row and 1 `-999` sentinel.
- Step 1 runs `run_stats_pipeline.py`, removing 1 exact duplicate, flagging `-999` as `missing_count=1` (never coerced to `0`), checking Shapiro-Wilk/Brown-Forsythe assumptions, routing `k=3` groups to One-way ANOVA / Kruskal-Wallis `H`, applying Holm-Bonferroni correction across the 2 tests, and reporting `eta_squared` + 95% CIs.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/run_stats_pipeline.py \
  --input-dir /input --out /app/work/stats_analysis.json --md-out /app/work/stats_report.md

python3 -B /skills/weekly-skill/scripts/validate_stats_output.py \
  --case-json /input/case.json --analysis-json /app/work/stats_analysis.json \
  --out-dir /app/output --out /app/work/validation_report.json
```
