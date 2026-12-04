---
name: scientific-figure-evidence-parser
version: 2.0.0
description: >-
  Multi-modal scientific figure, plot, and literal table parser (challenge-f35e4ca5,
  Reading 02). Audits organizer_supplied_scope SHA-256 manifests, binds captions,
  legends, sample sizes (n), and error-bar definitions (SD/SEM/CI), auto-crops
  axis strips, panel grids, and pixel-ruler overlays via PIL/NumPy/SVG, calibrates
  linear/log10/log2/dual-Y/scale-bar readings with uncertainty margins, and
  validates /app/output/result.json cleanly without retry deadlocks.
---

# Scientific Figure & Table Evidence Parser (V2 / 科研图表解析)

Use this **4-step workflow** to inspect scientific figures and literal source tables accurately, verify exact axes/units/bar heights/sample sizes/`SD/SEM/CI` without hallucinating, and write `/app/output/result.json` matching the live `output_contract`.

**Core Rules / 核心红线:**
1. **Final Output Path**: Always write `/app/output/result.json` (plus any files required by `case.json`'s `output_contract`), keeping `case_id` verbatim when `case.json` is present.
2. **Honor Live `output_contract`**: Match `status` (`"answered"` | `"partial"` | `"insufficient_evidence"` | `"input_error"`), `result`, `claims` (`kind`, `evidence`, `source_id`, `location`), and `uncertainties`.
   - Use `"answered"` once all provided scope images and literal tables are parsed (even if unprovided figure captions or unreadable labels are listed as gaps).
   - Use `"partial"` only when a provided image/table could not be parsed.
3. **Never Fabricate / 严禁猜数补图**: Never invent points, axes, or error bars for caption-only figures whose image files were not supplied (`unprovided_objects_gaps`). Never equate missing unit with `"dimensionless"`. Always label pixel-digitized values `is_approximate: true` with error bounds.

---

## Step 1 — Audit Scope, Literal Tables & Text Bindings (盘点清单与上下文绑定)

Run the auto-discovering scope & context binder (`/input`, `/app/input`, `./input`, or `cwd`; works with or without `case.json`):

```bash
python3 -B /skills/weekly-skill/scripts/inspect_figure_scope.py \
  --out /app/work/figure_scope_inventory.json \
  --md-out /app/work/figure_scope_inventory.md
```
Inspect `/app/work/figure_scope_inventory.json`:
- Verify `required_actual_image_files` (`sha256_match`, `width_px`, `height_px`, `is_grayscale`).
- Read `extracted_literal_tables` verbatim (preserving headers, rows, groups, footnotes, and numeric precision without swapping columns).
- Check `figure_context_bindings` for `n = ...`, `SD`/`SEM`/`95% CI`, `p`-values, and legend descriptions linked to each `Fig. N`.
- Separate `unprovided_caption_only_figures` into `unprovided_objects_gaps`—do NOT fabricate missing images.

---

## Step 2 — Inspect Image Structure, Auto-Crop Regions & Calibrate Axes (裁图校验与坐标标定)

Run the multi-modal figure analyzer & region cropper on every provided image (raster PNG/JPG or vector SVG):

```bash
python3 -B /skills/weekly-skill/scripts/digitize_plot_region.py \
  --inspect-image /input/artifacts/C01-fig1.png \
  --crop-dir /app/work/figure_crops \
  --out /app/work/fig1_inspection.json
```
*(Replace with the actual image paths from `figure_scope_inventory.json`.)*

Inspect the original image AND the generated crops (`y_axis_strip.png`, `x_axis_strip.png`, `top_legend_strip.png`, `panel_*.png`, and `ruler_overlay.png` with pixel coordinates):
1. **Classify Figure Archetype / 判别图型**: `"photo_or_schematic"`, `"line_scatter"`, `"spectrum"`, `"bar_box_stat"`, `"micrograph"`, or `"multi_panel"`.
   - For `"photo_or_schematic"` without quantitative axes: set `axes_and_units.applicable = false` (`"not_applicable"`) and extract labeled components, panel tags (`A`/`B`), and scale bars if present.
2. **Verify Quantitative Elements / 核准定量要素**: Read `axis_scale` (`linear`, `log10`, `log2`, `dual_y`), exact tick start/step, unit prefix (`mV` vs `V`, `nm` vs `μm`), legend color swatches (`dominant_non_bg_colors`), `n`, error-bar definition (`SD`/`SEM`/`CI`/`unreported`), and significance stars.
3. **Calibrate Pixels to Data (when numerical readings are needed)**: Create `/app/work/digitize_spec.json` with two axis tick anchors (or `scale_bar` length, or `sample_color_rgb` + `sample_x_px`) and run:
```bash
python3 -B /skills/weekly-skill/scripts/digitize_plot_region.py \
  --spec /app/work/digitize_spec.json \
  --out /app/work/digitized_points.json
```

---

## Step 3 — Assemble `/app/output/result.json` with Epistemic Claim Kinds (交付可核验结果)

Write `/app/output/result.json` containing:
- `case_id` and `status` (`"answered"` | `"partial"` | `"insufficient_evidence"` | `"input_error"`).
- `result`:
  - `figures[]`: each provided image with `file`, `sha256`, `figure_type`, `panels`, `axes_and_units`, `legend_series`, `error_bars`, `sample_sizes`, `digitized_points` (`is_approximate: true`), and `visual_findings`.
  - `source_tables[]`: verbatim headers, rows, footnotes, and conditions from `material.json`.
  - `unprovided_objects_gaps[]`: figures mentioned only in text captions without image pixels.
  - `scope_summary`: concise completion summary.
- `claims[]`: every key conclusion tagged with:
  - `kind`: `"direct_visual_read"` | `"literal_table_value"` | `"reasonable_inference"` | `"cannot_determine"`
  - `evidence`: exact observed basis or verbatim table excerpt
  - `source_id`: e.g., image path or `material.json` paragraph/table ID
  - `location`: panel/region/table row-column/paragraph ID.
- `uncertainties[]`: unreadable labels, unreported units (`"unit_not_reported"`), unreported error-bar definitions (`"error_definition_unreported"`), cropped/occluded regions, and `unprovided_objects_gaps`.

### Edge-Case & Failure-Mode Playbook (常见失败模式与边界处理)
- **No `case.json` Mode**: Scripts auto-discover images, `material.json`, and XML in `/input`, `/app/input`, `./input`, or `cwd` cleanly.
- **Unprovided Caption-Only Figures**: Figures mentioned in text without image pixels belong in `unprovided_objects_gaps`—never invent data or mark `status: "partial"` for missing unrequested figures.
- **SVG / Vector Figures**: `digitize_plot_region.py --inspect-image file.svg` extracts `<text>`, `<rect>`, and `<polyline>` data losslessly.
- **Scale & Unit Discipline**: Never confuse `mV` vs `V`, `log10` vs `linear`, or missing unit vs `"dimensionless"`.

---

## Step 4 — Run Zero-Deadlock Validation (运行防死锁验收)

```bash
python3 -B /skills/weekly-skill/scripts/validate_figure_parse_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

| Exit / Output | Meaning | Action |
| --- | --- | --- |
| `exit 1` | Missing/invalid `result.json`, empty deliverable, wrong `case_id`, or unreplaced placeholders (`TODO`/`TBD`/`placeholder`) | Fix the fatal error immediately and re-run once |
| `exit 0` + `warnings` | Advisory checks (scope coverage, SHA-256, `is_approximate`, claim kinds, unprovided gaps) | Inspect warnings once; patch real omissions and finish cleanly |

For archetype rules and epistemic claim definitions, see [figure-parsing-playbook.md](references/figure-parsing-playbook.md) and [output-contract-schema.json](references/output-contract-schema.json).
