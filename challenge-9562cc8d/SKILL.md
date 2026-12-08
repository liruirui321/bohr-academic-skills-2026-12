---
name: scientific-data-visualizer
version: 2.0.0
description: >-
  Reproducible publication-grade scientific data visualization skill (challenge-9562cc8d).
  Profiles CSV/TSV/JSON/SQLite datasets and data dictionaries, enforces chart-type anti-pattern
  rejections, applies colorblind-safe Okabe-Ito/NPG palettes, annotates explicit error bars
  (SD/SEM/95% CI), sample sizes n, and axis units, audits >=300 dpi PNG + zero-overlap SVG/PDF,
  and validates strict numerical parity against source data.
---

# Scientific Data Visualizer (`challenge-9562cc8d`)

Follow this 5-step protocol for `/input/case.json`, `/input/task.md`, and supplied CSV/TSV/JSON/SQLite tables or data dictionaries. Work under `/app/work`, write deliverables to `/app/output` (`result.json`, figure files, standalone `plot_figure.py`), and never fabricate data or drop anomalous records silently.

## Step 1 — Inventory Sources, Data Dictionary & Statistical Profile

Run the zero-dependency profiler first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_profile_viz.py \
  --input-dir /input \
  --out /app/work/viz_profile.json \
  --md-out /app/work/viz_profile.md
```
Confirm from `/app/work/viz_profile.json`:
- `case_id`, `output_contract`, dataset schemas, `data_dictionary` axis units, and SQLite table links.
- Missing/sentinel codes (`-999`, `NA`, `ND`), duplicates, IQR outliers, small-`n` groups (`n < 15` or `n < 2`), and zero-variance columns; flag missing units or degenerate groups in `uncertainties` without fabricating values.

## Step 2 — Select Chart Type & Reject Anti-Patterns

Match `data_type` + `analysis_goal` via [viz-selection-playbook.md](references/viz-selection-playbook.md):
- **Group comparison (`n < 15`)**: Individual jittered points + summary (`mean ± SD` or `median + IQR`), never naked bars.
- **Distribution (`n >= 15`)**: Boxplot/violin + points or histogram/ECDF (state binwidth/bandwidth).
- **Ordered time-series / bivariate**: Line + markers + `95% CI` ribbon, or scatter + fit (`r`/`rho`, `n`, `95% CI`).
- **High-cardinality (`> 10` categories)**: Horizontal dot/lollipop plot or small multiples, never crowded rotated labels or 3D pies.
- **Scale & baseline**: Linear bars/areas MUST start at `0`; log axes MUST state base (`log10`/`log2`) and log `<= 0` exclusions.
- Document `recommended_chart`, `rationale`, and `rejected_alternatives[]`.

## Step 3 — Encode Channels, Palettes, Error Bars & Layout

Read [palette-and-journal-specs.json](references/palette-and-journal-specs.json):
- Use colorblind-safe, grayscale-distinct palettes (`npg_nature_clean` or `okabe_ito_cvd_safe`; mute controls in `#94A3B8`; reject `jet`/`rainbow` and un-paired red-green).
- Use transparent legend/label backgrounds, remove top/right spines, set `#1E293B` ticks, enforce journal widths (`89 mm` / `183 mm`), `>= 6.5 pt` text, and CJK-safe fonts when needed.
- Every error bar MUST explicitly label `error_bar_type` (`SD`, `SEM`, `95% CI`, or `IQR`), sample size `n`, and physical axis units in both legend/axes and caption.

## Step 4 — Render Figures, Audit Overlaps & Assemble `result.json`

1. Write standalone `/app/output/plot_figure.py` (pinned seed, explicit paths/`rcParams`) and export `.png` (`>= 300 dpi`) + vector `.svg`/`.pdf`.
2. Audit rendered pixels, margins, and SVG text/label overlap:
```bash
python3 -B /skills/weekly-skill/scripts/render_and_audit_figure.py \
  --figures-dir /app/output \
  --out /app/work/figure_audit.json
```
3. Assemble `/app/output/result.json` (`case_id`, `output_contract`, `status`, `status_reason`, `result` with `dataset_summary`, `cleaning_and_rules`, `chart_selection`, `visual_encoding`, `figure_artifacts`, `plotted_statistics`, `annotations_and_caption`, `reproducibility`, plus grounded `evidence[]` and `uncertainties[]`).
4. Keep `status="success"` on clean solvable cases; use `status="partial"` only for genuine missing units, degenerate `n < 2`, or ambiguous/empty inputs.

## Step 5 — Run Deterministic Parity & Non-Deadlocking Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_viz_output.py \
  --case-json /input/case.json \
  --profile-json /app/work/viz_profile.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (missing deliverable, DPI `< 300`, label overlap/clipping, non-CVD palette, undeclared error bar/`n`/unit, truncated bar baseline, numeric parity mismatch, ungrounded excerpt, or placeholder text) until exit `0`.
