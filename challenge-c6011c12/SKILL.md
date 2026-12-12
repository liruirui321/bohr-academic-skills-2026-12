---
name: scientific-series-style-unifier
version: 2.1.0
description: >-
  Scientific figure series asset reuse and visual style unification skill
  (challenge-c6011c12, G01). Auto-discovers input directories, audits palette
  colorblind-safety/contrast, font-size/stroke/gridline drift, unifies SVG/CSS/mplstyle
  series with semantic color mapping and embedded icons, and emits symmetric result.json.
---

# Scientific Series Asset Reuse & Style Unification (`challenge-c6011c12`)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only implicit directories (e.g. `.DS_Store`). Keep inputs 100% read-only, work under `/app/work`, emit only contract deliverables plus `/app/output/result.json` (zero unrequested sidecars), and never fabricate missing renders or drop scientific content.

---

## Step 1 — Inspect Contract, Figures, Style Tokens, Assets & Terms

Run the zero-dependency inspector (omit `--input-dir` / `--case-json` to auto-discover):
```bash
python3 -B /skills/weekly-skill/scripts/inspect_series_case.py \
  --out /app/work/inspection.json
```
Verify in `/app/work/inspection.json`:
- `case_id`, `output_contract` paths, `input_mode` (`svg_series` vs `raster_only` vs `empty`), and any `parse_warnings` from corrupt JSON/SVG;
- Per-panel baseline shape/connector/text counts, `aspect_ratio`, `margins`, `orientation`, palette colors, `font_sizes` by role (`title`/`label`/`tick`/`legend`), `stroke_widths`, and pre-unification `consistency_before` score;
- Presence of `style.json` / `.mplstyle` / `.css`, `assets_map.json` + component `.svg` icons, `terms.csv`, and available PNG renderers.

---

## Step 2 — Unify Series Figures & Freeze Reusable Style Sheet

### Path A — Editable Vector Series (`svg_series`, Primary)
```bash
python3 -B /skills/weekly-skill/scripts/unify_svg_series.py \
  --out-dir /app/output \
  --work-dir /app/work
```
This deterministic pipeline:
1. Extracts `style.json` / `.mplstyle` / `.css` tokens (with Okabe-Ito colorblind-safe & WCAG contrast validation) into reusable `/app/output/unified_style_config.json` (and `/app/work/style_sheet.json`), including `semantic_color_mapping`, `style_patch`, and pre/post `consistency_metrics`;
2. Harmonizes `font-family`, role-based `font-size` (`title`/`label`/`tick`/`legend`), `stroke-width`, `corner_radius` (excluding background rects), gridline dashes, markers, and `#hex`/`rgb()`/named/CSS colors consistently across all figures;
3. Embeds `assets_map.json` icons scaled cleanly to target stage boxes inside `viewBox` bounds with harmonized palette strokes/fills;
4. Applies `terms.csv` replacements atomically longest-first across `<text>`/`<tspan>` without double-substituting values;
5. Preserves 100% of base nodes, connectors, and orientation, renders PNG previews when `rsvg-convert`/`cairosvg`/`inkscape` is available, and writes symmetric `/app/output/result.json`.

### Path B — Raster-Only Inputs (`raster_only`, When No SVGs Exist)
When only `.png`/`.jpg` inputs exist, freeze `unified_style_config.json` first. If an authorized image editor is available, edit each figure locking node counts, connectors, orientation, and terminology; otherwise preserve honest `status: "partial"` with `uncertainties[]` explaining the missing raster editor—never fabricate image edits.

---

## Step 3 — Run Non-Deadlocking 10-Point Geometric & Contract QA

```bash
python3 -B /skills/weekly-skill/scripts/audit_series_output.py \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
- **Status Discipline**: Clean solvable `svg_series` runs MUST emit `status: "success"` and `uncertainties: []`; use `status: "partial"` for `raster_only`, missing asset icons, or corrupt JSON/SVG warnings; use `"cannot_determine"` on empty inputs (`"failed"` if all figures are corrupt).
- **Symmetric `result.json`**: Top-level keys MUST stay strictly `case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties` (never copy `output_contract` path specs as top-level keys or write unrequested sidecars in `/app/output/`).
- Resolve any validation failure (XML validity, dropped nodes/connectors, orientation flip, off-palette color, font/stroke/size drift, out-of-bounds icon, unapplied `terms.csv`, dishonest `success`, ungrounded `evidence`) until exit `0`.

---

## Failure & Edge-Case Guardrails

- **Percent Lengths, Corrupt Inputs & Dotfiles**: Handle `width="100%"`, record `parse_warnings` on corrupt JSON/SVG instead of crashing, and ignore `.DS_Store`/hidden dotfiles.
- **Zero Fabrication**: Ground every `evidence[].verbatim_excerpt` in local input files and compute `consistency_metrics` from actual output SVGs.

References: [series-unification-playbook.md](references/series-unification-playbook.md) · [config-schema.json](references/config-schema.json) · [output-schema.json](references/output-schema.json).
