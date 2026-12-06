---
name: scientific-data-visualizer
version: 1.1.0
description: >-
  Reproducible publication-grade scientific data visualization skill (challenge-9562cc8d).
  Profiles CSV/TSV/JSON/SQLite datasets and data dictionaries, verifies data semantics and
  distributional assumptions, selects justified chart types with explicit anti-pattern rejections,
  enforces Okabe-Ito/NPG CVD-safe & grayscale-distinguishable palettes, checks font embedding
  and CJK safety, exports >=300 dpi PNG + vector SVG/PDF + plotted_values.json + reproducible
  script, and validates strict numerical parity between plotted marks and source data.
---

# Scientific Data Visualizer (`challenge-9562cc8d`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied CSV/TSV/JSON/SQLite tables or data dictionaries). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json`, figure files, `plotted_values.json`, standalone `plot_figure.py`, and captions), and never fabricate data or drop anomalous records silently.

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
- Never extrapolate or fabricate missing observations; report exclusions and cleaning rules explicitly in `cleaning_and_口径`.

---

## Step 2 — Select Chart Type & Reject Anti-Patterns

Match `data_type` + `analysis_goal` using [viz-selection-playbook.md](references/viz-selection-playbook.md):
- **Group comparison (`n < 15` or small replicates)**: Show individual data points + summary (`mean ± SD` or `median + IQR`), never naked bar-only plots hiding distributions.
- **Distribution (`n >= 15`)**: Boxplot/violin + jittered points or histogram/ECDF (note binwidth or KDE bandwidth).
- **Ordered time-series / dose-response**: Line + markers + ribbon/error band; never unordered grouped bars or pie charts.
- **Correlation / bivariate**: Scatter + regression/smooth fit with equation/`r`/`rho`/`n` and confidence band.
- **High-cardinality categories (`> 8–10`)**: Horizontal dot/lollipop plot or top-N + `"Other"` / small multiples (`facet`), never cramped rotated x-labels or 3D pie charts.
- **Scale & baseline rules**: Linear bar/area charts MUST anchor baseline at `0` unless switched to dot/lollipop/interval plot with disclosed truncated range; log axes MUST be labeled (`log10` or `log2`) with zero/non-positive values handled transparently.
- Always document `recommended_chart`, `rationale`, and `rejected_alternatives[]` with concrete reasons.

---

## Step 3 — Encode Channels, Colorblind/Grayscale Safety & Fonts

Read [palette-and-journal-specs.json](references/palette-and-journal-specs.json):
- Use colorblind-safe AND grayscale-distinguishable palettes (NPG Nature or Okabe-Ito; mute controls in `#94A3B8` slate; avoid red-green pairings without shape/linestyle redundancy; verify grayscale luminance separation `ΔL* > 15`).
- Bind one semantic color consistently per category across all panels; never reuse a categorical hue for a continuous gradient in the same figure.
- Use transparent legend/label backgrounds, remove top/right spines, set dark slate ticks (`#1E293B`), enforce physical column width (`89 mm` single or `183 mm` double column), minimum font `>= 6.5 pt` at final width, embedded vector fonts (`pdf.fonttype = 42`, `svg.fonttype = 'path'` or embedded font), and CJK-safe font discovery. If font embedding fails or a CJK glyph is missing, log `font_fallback: <family>` in `uncertainties`—never silently substitute.
- Every error bar MUST explicitly state `error_bar_type` (`SD`, `SEM`, or `95% CI`) and sample size `n` in axis/legend context and caption.

---

## Step 4 — Render Figures, Emit `plotted_values.json`, Audit & Assemble `result.json`

1. Write a standalone reproducible script `/app/output/plot_figure.py` (pinned seed, explicit paths, `dpi >= 300`, physical figsize matching `89 mm` or `183 mm`) and run it to export vector (`.svg` or `.pdf`), raster (`.png` at `>= 300 dpi`), and `/app/output/plotted_values.json` (one record per plotted series/mark: `panel, group_key, group_or_series, x, summary_metric, summary_value, err_low, err_high, error_bar_type, n, units`).
2. Audit pixels, grayscale/CVD separation, margins, and font embedding:
```bash
python3 -B /skills/weekly-skill/scripts/render_and_audit_figure.py \
  --figures-dir /app/output \
  --out /app/work/figure_audit.json
```
3. Assemble `/app/output/result.json` containing:
   - `case_id`, all `output_contract` fields, `status` (`"success" | "partial" | "cannot_determine" | "failed"`), `status_reason`.
   - `result`: `dataset_summary`, `cleaning_and_口径`, `chart_selection`, `visual_encoding`, `figure_artifacts` (paths, formats, DPI, physical `width_mm`, pixel dims), `plotted_statistics` (matching `plotted_values.json` & source), `annotations_and_caption` (standalone publication caption, units, stats method), `reproducibility` (`script_path`, `python_version`, `package_versions`, `seed`).
   - `evidence`: verbatim excerpts grounded in `/input` files/dictionaries/SQLite schemas; `uncertainties`: missing units, small-`n` groups, outliers, log non-positives, or font fallback notes.

---

## Step 5 — Run Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_viz_output.py \
  --case-json /input/case.json \
  --profile-json /app/work/viz_profile.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (missing deliverable, DPI `< 300`, margin clipping, missing font embedding/CVD audit, undeclared error-bar metric, truncated bar baseline, numeric parity mismatch across `plotted_statistics`, `plotted_values.json`, and `viz_profile.json`, ungrounded excerpt, or placeholder text) until exit code `0`.
