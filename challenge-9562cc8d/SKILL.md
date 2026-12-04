---
name: scientific-data-visualizer
version: 1.0.0
description: >-
  Reproducible publication-grade scientific data visualization skill (challenge-9562cc8d).
  Profiles CSV/TSV/JSON/SQLite datasets and data dictionaries, verifies data semantics and
  distributional assumptions, selects justified chart types with explicit anti-pattern rejections,
  maps colorblind-safe Okabe-Ito/NPG palettes and transparent annotations (units, n, explicit
  SD/SEM/95% CI error bars), renders >=300 dpi PNG + vector SVG/PDF figures with reproducible
  scripts, and validates strict numerical parity between plotted elements and source data.
---

# Scientific Data Visualizer (`challenge-9562cc8d`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied CSV/TSV/JSON/SQLite tables or data dictionaries). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json`, rendered figure files, standalone reproducible plotting script, and captions), and never fabricate data or drop anomalous records silently.

---

## Step 1 — Inventory Sources, Data Dictionary & Statistical Profile

Run the zero-dependency profiler first (supports CSV/TSV/JSON and SQLite `.db`/`.sqlite` databases):
```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_profile_viz.py \
  --input-dir /input \
  --out /app/work/viz_profile.json \
  --md-out /app/work/viz_profile.md
```
Confirm from `/app/work/viz_profile.json`:
- `case_id`, `output_contract`, dataset schemas, column units/semantics from any data dictionary, and SQLite table relationships.
- Missing values, sentinel codes (`-999`, `NA`, `ND`), exact/near-duplicate rows, extreme outliers, small-`n` groups (`n < 8`), and zero-variance columns.
- Never extrapolate or fabricate missing observations; report exclusions and cleaning rules explicitly in `data_口径` / `cleaning_rules`.

---

## Step 2 — Select Chart Type & Reject Anti-Patterns

Match `data_type` + `analysis_goal` using [viz-selection-playbook.md](references/viz-selection-playbook.md):
- **Group comparison (`n < 15` or small replicates)**: Show individual data points + summary (`mean ± SD` or `median + IQR`), never naked bar-only plots hiding distributions.
- **Distribution (`n >= 15`)**: Boxplot/violin + jittered points or histogram/ECDF (note binwidth or KDE bandwidth).
- **Ordered time-series / dose-response**: Line + markers + ribbon/error band; never unordered grouped bars or pie charts.
- **Correlation / bivariate**: Scatter + regression/smooth fit with equation/`r`/`rho`/`n` and confidence band.
- **High-cardinality categories (`> 8–10`)**: Horizontal dot/lollipop plot or top-N + `"Other"` / small multiples (`facet`), never cramped rotated x-labels or 3D pie charts.
- **Scale & baseline rules**: Linear bar/area charts MUST anchor baseline at `0` unless explicitly switched to dot/lollipop/interval plot with disclosed truncated range; log-transformed axes MUST be labeled explicitly (`log10` or `log2`) and zero/non-positive values handled transparently.
- Always document `recommended_chart`, `rationale`, and `rejected_alternatives[]` with concrete reasons.

---

## Step 3 — Encode Channels, Palettes & Journal Layout

Read [palette-and-journal-specs.json](references/palette-and-journal-specs.json):
- Use colorblind-safe, grayscale-distinguishable palettes (NPG Nature crisp light palette or Okabe-Ito; mute baselines/controls in `#94A3B8` slate gray; avoid red-green pairings without shape/linestyle redundancy).
- Bind one semantic color consistently per category across all panels; never reuse a categorical hue for a continuous gradient in the same figure.
- Use **transparent legend/label backgrounds**, remove top/right spines, set dark slate ticks (`#1E293B`), enforce target journal column width (`89 mm` single-column or `183 mm` double-column), minimum readable font (`>= 6.5 pt` at final width), and CJK-safe font discovery when Chinese labels appear.
- Every error bar MUST explicitly state `error_bar_type` (`SD`, `SEM`, or `95% CI`) and sample size `n` in both axis/legend context and caption.

---

## Step 4 — Render Reproducible Figures, Audit Pixels & Assemble `result.json`

1. Write a standalone reproducible script under `/app/output/plot_figure.py` (with pinned seed, explicit input paths, explicit matplotlib `rcParams`, and clean font handling) and run it to export both vector (`.svg` or `.pdf`) and raster (`.png` at `>= 300 dpi`).
2. Audit the rendered figures:
```bash
python3 -B /skills/weekly-skill/scripts/render_and_audit_figure.py \
  --figures-dir /app/output \
  --out /app/work/figure_audit.json
```
3. Assemble `/app/output/result.json` containing:
   - `case_id` (exact match), all `output_contract` fields, `status` (`"success" | "partial" | "cannot_determine" | "failed"`), `status_reason`.
   - `result`: `dataset_summary`, `cleaning_and_口径`, `chart_selection` (`recommended_chart`, `rationale`, `rejected_alternatives`), `visual_encoding`, `figure_artifacts` (paths, formats, DPI, dimensions), `plotted_statistics` (exact group `n`, summary value, `error_bar_type`, error magnitude, units, axis bounds), `annotations_and_caption` (standalone publication caption, units, stats method), `reproducibility` (`script_path`, `python_version`, `package_versions`, `seed`).
   - `evidence`: verbatim excerpts grounded in `/input` files/dictionaries/SQLite schemas.
   - `uncertainties`: missing units, small-`n` groups, outliers kept/excluded, non-positive values on log scales, or font fallback notes.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_viz_output.py \
  --case-json /input/case.json \
  --profile-json /app/work/viz_profile.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (missing figure/script deliverable, DPI `< 300`, undeclared error-bar metric, truncated bar baseline, numeric mismatch between `plotted_statistics` and `viz_profile.json`, ungrounded excerpt, or placeholder text) until exit code `0`.
