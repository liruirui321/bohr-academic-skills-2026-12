# Synthetic Walkthrough (`challenge-c0e1e220` v2.0.0)

> **Illustrative Only**: All table names, groups, units, and statistics below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-STAT-01"`, with `/input/assay.sqlite` (3 treatment arms `Ctrl`, `LowDose`, `HighDose`, continuous `response_uM` and `baseline_uM`, categorical `sex`, 1 exact duplicate row, 1 `-999` sentinel) and `/input/data_dictionary.md` documenting `response_uM` (`uM`) while omitting `baseline_uM` (`unit_not_reported`).
- Step 1 runs `run_stats_pipeline.py`: auto-discovers inputs, removes 1 duplicate, excludes `-999` as missing, extracts `uM` and flags `unit_not_reported`, routes `k=3` groups to One-way ANOVA / Kruskal-Wallis `H` + Holm-adjusted post-hoc pairs (when `p < 0.05`), runs Pearson/Spearman bivariate correlation with Fisher-z 95% CI, and runs Chi-square + Cramér's `V` on categorical pairs.

## 2. Commands
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/run_stats_pipeline.py \
  --out /app/work/stats_analysis.json --md-out /app/work/stats_report.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_stats_output.py \
  --analysis-json /app/work/stats_analysis.json \
  --out /app/work/validation_report.json
```
