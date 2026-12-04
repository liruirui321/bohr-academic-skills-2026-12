# Synthetic Walkthrough (`challenge-9562cc8d` — Scientific Data Visualization, V2)

> **Illustrative Only**: All dataset values, group names, and file paths below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-VIZ-01"` requesting publication comparison of compressive response across three synthetic alloy treatments (`Ctrl`, `TreatA`, `TreatB`) stored in `/input/alloy_measurements.sqlite`.
- **Step 1**: Profiles the SQLite table and any data dictionaries via `inspect_and_profile_viz.py`, returning exact `grouped_stats` (`n=10` per group), skewness/log-scale flags, and `plot_ready_specs` (89 mm single-column layout, Okabe-Ito/NPG palette, caption template).
- **Step 2–3**: Selects a **bar-plus-jittered-individual-points plot with `SD` error bars**, `baseline_zero_respected=true`, transparent legend background, and NPG colorblind-safe palette (`#94A3B8` for `Ctrl`, `#3C5488` for `TreatA`, `#E64B35` for `TreatB`), explicitly rejecting a pie chart and naked bar plot. Exports `figure1.svg` + `300 dpi` `figure1.png` via `/app/output/plot_figure.py` and runs `render_and_audit_figure.py` (checking non-blank canvas, DPI `>= 300`, 2px edge clipping, and whitespace coverage).
- **Step 4**: Writes `/app/output/result.json` and runs `validate_viz_output.py` once (`exit 0`, `critical_errors: []`).

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_profile_viz.py \
  --input-dir /input --out /app/work/viz_profile.json --md-out /app/work/viz_profile.md

python3 -B /app/output/plot_figure.py

python3 -B /skills/weekly-skill/scripts/render_and_audit_figure.py \
  --out-dir /app/output --out /app/work/figure_audit.json

python3 -B /skills/weekly-skill/scripts/validate_viz_output.py \
  --case-json /input/case.json --profile-json /app/work/viz_profile.json \
  --out-dir /app/output --out /app/work/validation_report.json
```
