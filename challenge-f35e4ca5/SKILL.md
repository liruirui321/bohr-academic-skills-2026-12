---
name: scientific-figure-evidence-parser
version: 3.0.0
description: >-
  Scientific figure, SVG vector, raster plot, and literal table parser
  (challenge-f35e4ca5, Reading 02). Verifies scope SHA-256, extracts SVG axes,
  log10/linear scales, legend-to-series bindings, error bars, and trend
  direction, computes pixel_uncertainty_bound for rasters, keeps crops strictly
  in /app/work/, and validates /app/output/result.json without retry deadlocks.
---

# Scientific Figure & Table Evidence Parser (科研图表解析)

Run this **4-step workflow** to parse supplied figures and literal tables accurately, verify axes/units/`log10` vs `linear` scales/legend bindings/error bars/`n`, and write `/app/output/result.json` matching `output_contract`.

**Core Rules:**
1. **Clean Output Contract**: Write `/app/output/result.json` (plus any explicit `output_contract` files), preserving `case_id` verbatim. Keep debug crops and ruler overlays strictly in `/app/work/`—never leave unrequested PNGs in `/app/output/`.
2. **Honest Status**: Emit `status="success"` (or `"answered"` if explicitly required by `output_contract`) when all provided scope figures and tables parse cleanly—even if unprovided caption-only figures exist in `unprovided_objects_gaps`. Use `"partial"` only when a provided file is missing, corrupt, blurry/unreadable, or lacks essential units/error definitions.
3. **Zero Fabrication**: Never invent points for `unprovided_objects_gaps`, never equate missing unit with `"dimensionless"`, and always attach `is_approximate: true` plus `pixel_uncertainty_bound` on digitized raster points without hallucinating 4-decimal precision from coarse/blurry rasters.

## Step 1 — Audit Scope, Tables, SVG Geometry & Context Bindings

```bash
python3 -B /skills/weekly-skill/scripts/inspect_figure_scope.py \
  --crop-dir /app/work/figure_crops \
  --out /app/work/figure_scope_inventory.json \
  --md-out /app/work/figure_scope_inventory.md
```
Inspect `/app/work/figure_scope_inventory.json`:
- Confirm `sha256_match`, `readable`, `extracted_literal_tables` (JSON/XML/CSV/TSV verbatim), `figure_context_bindings` (`n`, `SD`/`SEM`/`95% CI`, `p`), and `unprovided_caption_only_figures`.
- For `.svg` figures, inspect `svg_analysis`: `axes_and_units` (`linear` vs `log10` vs `log2`, units), `legend_series`, `series_data` trends, and calibrated `error_bars`.

## Step 2 — Crop Regions, Verify Scale & Digitize Raster Plots

```bash
python3 -B /skills/weekly-skill/scripts/digitize_plot_region.py \
  --inspect-image /input/artifacts/fig1.png \
  --crop-dir /app/work/figure_crops \
  --out /app/work/fig1_inspection.json
```
Check the crops in `/app/work/figure_crops/` (`y_axis_strip.png`, `x_axis_strip.png`, `top_legend_strip.png`, `ruler_overlay.png`) and `pixel_uncertainty_bound`. For numerical digitization, build `/app/work/digitize_spec.json` with tick anchors (`linear`, `log10`, `log2`, `dual_y`, or `scale_bar`) and `series_specs`:
```bash
python3 -B /skills/weekly-skill/scripts/digitize_plot_region.py \
  --spec /app/work/digitize_spec.json \
  --out /app/work/digitized_points.json
```
Verify `scale_verification` (never confuse `log10` with `linear` or `mV` with `V`), `series_trends`, and `pixel_uncertainty_bound`.

## Step 3 — Write `/app/output/result.json` with Epistemic Claims

Include:
- `case_id`, `status` (`"success"` | `"answered"` | `"partial"` | `"insufficient_evidence"` | `"input_error"`), and `status_reason`.
- `result`: `figures[]` (`file`, `sha256`, `figure_type`, `axes_and_units`, `legend_series`, `error_bars`, `sample_sizes`, `digitized_points` with `is_approximate: true` and `pixel_uncertainty_bound`, `trend`), `source_tables[]`, and `unprovided_objects_gaps[]`.
- `claims[]`: tagged `kind` (`"direct_visual_read"` | `"literal_table_value"` | `"reasonable_inference"` | `"cannot_determine"`), `evidence`, `source_id`, `location`.
- `uncertainties[]`: unreported units (`"unit_not_reported"`), unreported error definitions (`"error_definition_unreported"`), blurry rasters, and unprovided figure gaps.

## Step 4 — Zero-Deadlock Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_figure_parse_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- `exit 1`: Missing/invalid `result.json`, empty deliverable, wrong `case_id`, or `TODO`/`TBD`/placeholder text. Fix and re-run once.
- `exit 0` with `warnings`: Advisory scope/SHA/`pixel_uncertainty_bound`/sidecar checks; patch real omissions and finish.

See [figure-parsing-playbook.md](references/figure-parsing-playbook.md) and [output-contract-schema.json](references/output-contract-schema.json).
