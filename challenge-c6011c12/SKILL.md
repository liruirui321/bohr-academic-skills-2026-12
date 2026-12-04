---
name: scientific-series-style-unifier
version: 1.0.0
description: >-
  Scientific figure series asset reuse and visual style unification skill
  (challenge-c6011c12, G01). Extracts reusable style tokens and asset mappings,
  unifies SVG/raster figure series across colors, fonts, strokes, and embedded
  vector icons while preserving 100% of original nodes, connectors, orientation,
  and scientific terminology, and emits verified deliverables plus result.json.
---

# Scientific Series Asset Reuse & Style Unification (G01)

Follow this 4-step workflow for every case (`/input/case.json` or manifest + `/input/` assets -> `/app/output/`). Always deliver real generated files (`SVG`, `PNG` when supported/required, reusable `unified_style_config.json`, and `/app/output/result.json`), never advice alone.

---

## Step 1 — Inspect Case Contract, Figures, Style Tokens, Assets Map, and Terms

Run the zero-dependency inspector first into `/app/work/inspection.json`:
```bash
python3 /skills/weekly-skill/scripts/inspect_series_case.py \
  --case-json /input/case.json \
  --out /app/work/inspection.json
```
Verify:
- `case_id` and all required fields/paths in `output_contract` (e.g., `series_a`, `series_b`, `series_c`, `style_config`, `assets_map`, `result.json`);
- Input mode (`svg_series` vs `raster_only`);
- Original node/shape/text/connector counts and canvas orientation (`landscape` vs `portrait`) per figure;
- Presence of `style.json`, `assets_map.json` + component icon `.svg`s, and `terms.csv`.

---

## Step 2 — Unify Series Figures & Build Reusable Style Configuration

### Path A — Editable Vector Series (`svg_series`, Primary)
Run the deterministic SVG series unifier to process all series figures cleanly at XML/DOM level without losing a single node or arrow:
```bash
python3 /skills/weekly-skill/scripts/unify_svg_series.py \
  --case-json /input/case.json \
  --out-dir /app/output
```
This script:
1. Extracts canonical Style Tokens from `style.json` (palette hexes, `font_family`, font sizes, `stroke_width`, corner radius, background) into a reusable `/app/output/unified_style_config.json`;
2. Applies uniform `font-family`, normalized font scale, harmonized palette fills/strokes (mapping domain categories consistently across `series_a`, `series_b`, `series_c`, ...), and uniform stroke widths across every figure in the series;
3. Embeds component icons (`sample_tube.svg`, `incubator.svg`, `plate_reader.svg`, etc.) from `assets_map.json` cleanly into matching target stage containers (`<g>` wrappers inheriting unified palette/stroke tokens) while preserving all parent scientific nodes;
4. Applies `terms.csv` terminology standardizations across `<text>` and `<tspan>` labels consistently across all figures;
5. Preserves original canvas aspect/orientation, node topology, and arrows 1:1;
6. Renders `.png` previews alongside each `.svg` via `rsvg-convert` / `cairosvg` / `inkscape` when installed, and writes `/app/output/result.json` satisfying every key in `output_contract`.

### Path B — Raster-Only Inputs (`raster_only`, When No SVG Inputs Exist)
If a case supplies only raster images (`.png`/`.jpg`) and an image-generation/editing tool is configured in the environment:
1. Extract and freeze `unified_style_config.json` + `asset_mapping.json` first;
2. Invoke the image editor per figure with explicit instructions locking all existing nodes, counts, arrows, layout orientation, and terminology while matching the unified palette/font/icon tokens;
3. Write generated image paths and metadata honestly to `/app/output/result.json`. If neither SVG inputs nor an image-gen tool exists, report that runtime limitation transparently in `result.json`.

---

## Step 3 — Run 10-Point Deterministic QA Audit

Before finishing, audit every generated figure, reusable config, and `result.json` contract field:
```bash
python3 /skills/weekly-skill/scripts/audit_series_output.py \
  --case-json /input/case.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Fix any non-zero exit (missing `output_contract` fields, XML syntax errors, dropped base nodes/connectors, orientation flip, cross-figure font/color mismatch, missing `assets_map.json` icons, unapplied `terms.csv` labels, missing `unified_style_config.json`, or corrupt PNGs) until `audit_series_output.py` exits `0`.

---

## Step 4 — Verify Deliverables & Summarize Concisely

- Confirm every path referenced in `/app/output/result.json` exists inside `/app/output/` and is non-empty.
- Never fabricate check outcomes, external web lookups, or missing renderer runs; record actual tools used cleanly in `/app/output/result.json`.
- For full token tables and edge-case rules, consult [series-unification-playbook.md](references/series-unification-playbook.md).
