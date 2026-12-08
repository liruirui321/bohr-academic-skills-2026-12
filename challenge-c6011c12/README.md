# Scientific Series Asset Reuse & Style Unification (`challenge-c6011c12`, G01)

Reusable Harbor/DSH skill for **科研绘图｜G01｜系列图的素材与风格统一（`challenge-c6011c12`）**. Auto-discovers input directories (`[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty/hidden-only dirs), freezes `unified_style_config.json`, unifies SVG/raster figure series across colors, fonts, strokes, corner radii, embedded `assets_map.json` icons, and `terms.csv` while preserving 100% of nodes, connectors, and orientation, and emits symmetric `result.json` with zero unrequested sidecars.

## Structure
- `SKILL.md`: 3-step Harbor workflow with auto-discovery, Path A/B guidance, symmetric `result.json`, and 10-point QA loop.
- `scripts/inspect_series_case.py`: Auto-discovering case & SVG/raster/style/assets/terms inspector (Python 3.9+ stdlib).
- `scripts/unify_svg_series.py`: Style-token extractor, palette/font/stroke/corner harmonizer, dynamic viewBox-bounded icon embedder, longest-first `terms.csv` applier, PNG preview renderer (`rsvg-convert` / `cairosvg` / `inkscape`), and symmetric `result.json` writer.
- `scripts/audit_series_output.py`: 10-point validator verifying symmetric keys, zero unrequested sidecars, `output_contract` paths, SVG XML, 1:1 node/connector counts, orientation, palette/font parity, icon bounds, `terms.csv`, PNG IHDR + pixel non-blank check, and grounded `evidence`.
- `references/`: `series-unification-playbook.md`, `config-schema.json`, `output-schema.json`.
- `examples/`: `synthetic_walkthrough.md`, `synthetic_result_sample.json`.
- `tests/test_series_skill.py`: Pytest suite covering Harbor compliance, `./input/.DS_Store -> ./materials` fallback, 4 archetypes, edge cases, and 12 negative QA mutations.

## Quick Usage
```bash
python3 -B scripts/inspect_series_case.py --out /app/work/inspection.json
python3 -B scripts/unify_svg_series.py --out-dir /app/output --work-dir /app/work
python3 -B scripts/audit_series_output.py --out-dir /app/output --out /app/work/audit_report.json
```
