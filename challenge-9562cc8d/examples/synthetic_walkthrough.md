# Synthetic Walkthrough (`challenge-9562cc8d` — Scientific Data Visualization)

> **Illustrative Only**: All dataset values, group names, and file paths below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-VIZ-01"` requesting publication comparison of compressive response across three synthetic alloy treatments (`Ctrl`, `TreatA`, `TreatB`) stored in `/input/alloy_measurements.sqlite`.
- Step 1 profiles the SQLite table via `inspect_and_profile_viz.py`, finding `n=10` per group, zero missing values, and non-zero dispersion (`SD`).
- Step 2–3 selects a **bar-plus-jittered-individual-points plot with `SD` error bars**, `baseline_zero_respected=true`, and NPG colorblind-safe palette (`#94A3B8` for `Ctrl`, `#3C5488` for `TreatA`, `#E64B35` for `TreatB`), explicitly rejecting a pie chart and naked bar plot.
- Step 4 runs `/app/output/plot_figure.py` to export vector `figure1.svg` + `300 dpi` `figure1.png`, audits pixel integrity with `render_and_audit_figure.py`, and writes `/app/output/result.json`.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_profile_viz.py \
  --input-dir /input --out /app/work/viz_profile.json --md-out /app/work/viz_profile.md

python3 -B /app/output/plot_figure.py

python3 -B /skills/weekly-skill/scripts/render_and_audit_figure.py \
  --figures-dir /app/output --out /app/work/figure_audit.json

python3 -B /skills/weekly-skill/scripts/validate_viz_output.py \
  --case-json /input/case.json --profile-json /app/work/viz_profile.json \
  --out-dir /app/output --out /app/work/validation_report.json
```
