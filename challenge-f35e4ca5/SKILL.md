---
name: scientific-figure-evidence-parser
version: 1.0.0
description: >-
  Source-bound scientific figure and table parsing skill (challenge-f35e4ca5, Reading 02).
  Audits organizer_supplied_scope image manifests (SHA-256, dimensions, color/grayscale),
  extracts literal source tables from material.json verbatim without unit-guessing or column
  swapping, distinguishes linear/log10/dual axes and photos/schematics, performs calibrated
  pixel-to-data coordinate digitization with explicit error margins, separates unprovided
  caption-only figure gaps from required tasks, and anchors every claim with kind, evidence,
  source_id, and location.
---

# Scientific Figure & Table Evidence Parser (`challenge-f35e4ca5`, Reading 02)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, `material.json`, and supplied image/artifact files). Work under `/app/work`, write final deliverables to `/app/output/result.json` matching the case's `output_contract`, and never fabricate unprovided figure pixels, missing units, or unreadable quantities.

---

## Step 1 — Audit Supplied Scope, SHA-256 & Literal Source Tables

Run the scope & table inventory script first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_figure_scope.py \
  --input-dir /input \
  --out /app/work/figure_scope_inventory.json \
  --md-out /app/work/figure_scope_inventory.md
```
Confirm from `/app/work/figure_scope_inventory.json`:
- `case_id`, `output_contract` (`case_id`, `status`, `result`, `claims`, `uncertainties`), and `organizer_supplied_scope` (if present).
- **Mandatory Objects**: Every image in `required_actual_image_files` (with verified SHA-256 and dimensions) and every literal table ID in `required_literal_source_table_ids` (plus all literal tables in `material.json`).
- **Unprovided Objects Boundary**: Figures mentioned only by text captions (`Fig. 2`, `Fig. 3`, etc.) whose image files were NOT provided must be recorded in `unprovided_objects_gaps`—NEVER fabricate their data points, axes, or error bars, and do NOT misuse `status: "partial"` to imply unprovided figures are unfinished deliverables when all supplied scope items are completed.

---

## Step 2 — Classify Figure Type & Axis/Scale Semantics

Inspect each provided image directly (render/crop if multi-panel or dense):
- Classify `figure_type`: `"photo_or_schematic"`, `"line_scatter"`, `"spectrum"`, `"bar_box_stat"`, `"micrograph"`, or `"multi_panel"`.
- **Photos / Schematics**: When a figure is an experimental photograph, hardware/specimen diagram, or conceptual schematic without quantitative axes, set `axes_and_units.applicable = false` (`"not_applicable"`) and extract structural/component labels, panel tags, and scale bars if present.
- **Quantitative Plots**: Read `axis_scale` (`linear`, `log10`, `log2`, `dual_y`), exact tick start/interval, unit prefix (`mV` vs `V`, `nm` vs `μm`), legend-to-series mapping (color/marker/linestyle), error bar semantics (`SD`/`SEM`/`CI`/`unreported`), and significance markers.
- **Source Fidelity**: Missing unit != `"dimensionless"`—record `"unit_not_reported"`. Never treat plotted glyph shapes as physical peak profiles.

---

## Step 3 — Perform Calibrated Extraction & Verbatim Table Preservation

1. **Pixel-to-Data Digitization (when quantitative readings are requested)**:
   Use [digitize_plot_region.py](scripts/digitize_plot_region.py) with two anchor ticks per axis (`linear` or `log10`) or scale-bar pixel length:
   ```bash
   python3 -B /skills/weekly-skill/scripts/digitize_plot_region.py \
     --spec /app/work/digitize_spec.json \
     --out /app/work/digitized_points.json
   ```
   Always label pixel-extracted numbers with `is_approximate: true` and explicit `uncertainty_margin`.
2. **Literal Source Tables**: Copy table headers, rows, groups, footnotes, and numeric formatting **verbatim** from `material.json`. Never swap columns or normalize numbers by physical intuition; record any unit conflict or anomaly in `uncertainties`.

---

## Step 4 — Assemble `/app/output/result.json` with Epistemic Claim Kinds

Ensure `/app/output/result.json` satisfies `output_contract`:
- `case_id`: exact match from `/input/case.json`.
- `status`: strictly one of `"answered"`, `"partial"`, `"insufficient_evidence"`, `"input_error"`.
  - Use `"answered"` when all provided scope images and literal tables have been boundedly parsed (even if unreadable elements or unprovided figure captions are honestly listed).
  - Use `"partial"` only when some provided scope images/tables remain unparsed.
- `result`: `figures[]`, `source_tables[]`, `unprovided_objects_gaps[]`, and `scope_summary`.
- `claims[]`: every key conclusion with:
  - `kind`: `"direct_visual_read" | "literal_table_value" | "reasonable_inference" | "cannot_determine"`
  - `evidence`: exact observed basis or verbatim source excerpt
  - `source_id`: e.g., image filename (`artifacts/C01-fig1.png`) or `material.json` ID (`C01-P003`)
  - `location`: panel/region/table row-column/paragraph ID
- `uncertainties[]`: unreadable labels, unreported error-bar definitions, missing units, cropped regions, source conflicts, and `unprovided_objects_gaps`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_figure_parse_output.py \
  --case-json /input/case.json \
  --inventory-json /app/work/figure_scope_inventory.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit until exit code `0`. For detailed rules per figure archetype, read [figure-parsing-playbook.md](references/figure-parsing-playbook.md).
