# Scientific Relation Diagram Arrow Correction & Layout Reflow (`challenge-1233bebf` / G02)

Reusable Harbor/DSH skill for **科研绘图｜G02｜关系图的箭头校正与版面重排（`challenge-1233bebf`）**. Auto-discovers input directories (`[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty/hidden-only dirs), fixes reversed/convergent/inhibition/bidirectional arrows, reflows diagrams cleanly between horizontal (`LR`) and vertical (`TB`) orientations without dropping nodes or labels, verifies geometric and pixel integrity, and emits `figure.png`, `changes.md`, and symmetric `result.json` with zero unrequested sidecars.

## Structure
- `SKILL.md`: 4-step Harbor agent workflow (`inspect` -> `reconcile` -> `render` -> `10-point geometric & pixel audit`).
- `scripts/inspect_relation_case.py`: Auto-discovering inspector normalizing heterogeneous `relations.json` schemas, parsing explicit conversion clauses (`原图横版，改为竖版`), inspecting `original.png`, and writing `/app/work/diagram_spec.json`.
- `scripts/render_relation_diagram.py`: `2x`-supersampled Pillow layout & arrow engine with interior-node-safe outer-corridor routing, distributed ports, opposing-edge offset separation (`±12 px`), collision-free label pills, `changes.md`, `/app/work/render_manifest.json`, and symmetric `/app/output/result.json`.
- `scripts/audit_relation_output.py`: 10-point validator verifying symmetric keys, zero unrequested sidecars, `figure.png`/`changes.md`, orientation, pixel non-blankness + node-bbox ink, 100% node retention, 100% edge direction/polarity fidelity, zero overlaps, zero edge-node crossings, canvas bounds, and grounded `evidence`.
- `references/`: `relation-layout-playbook.md`, `relations-schema.json`, `output-schema.json`.
- `examples/`: `synthetic_walkthrough.md`, `synthetic_relations_sample.json`.
- `tests/test_relation_skill.py`: Pytest suite covering Harbor compliance, `./input/.DS_Store -> ./materials` fallback, layout conversion parsing, 4 archetypes, middle-node outer-corridor routing, and 12 negative QA mutations.

## Quick Usage
```bash
python3 -B scripts/inspect_relation_case.py --out /app/work/inspection.json --write-spec /app/work/diagram_spec.json
python3 -B scripts/render_relation_diagram.py --spec-json /app/work/diagram_spec.json --out-dir /app/output --work-dir /app/work
python3 -B scripts/audit_relation_output.py --spec-json /app/work/diagram_spec.json --out-dir /app/output --work-dir /app/work
```
