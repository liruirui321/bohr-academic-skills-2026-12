# Scientific Relation Diagram Arrow Correction & Layout Reflow (`challenge-1233bebf` / G02)

Reusable Harbor/DSH skill for fixing incorrect or reversed arrows (convergent, divergent, feedback, inhibition, bidirectional) in scientific mechanism/flowchart figures and reflowing layouts cleanly between horizontal (`LR`) and vertical (`TB`) orientations.

## Structure
- `SKILL.md`: 4-step Harbor agent workflow (`inspect` -> `lock spec` -> `render` -> `10-point audit`).
- `scripts/inspect_relation_case.py`: Normalizes heterogeneous `relations.json` schemas, inspects `original.png`, detects target orientation from `task.md`/`relations.json`, and writes `/app/work/diagram_spec.json`.
- `scripts/render_relation_diagram.py`: 2x-supersampled Pillow diagram layout and arrow engine with multi-port convergent/divergent routing, opposing-edge separation, outer-corridor feedback routing, collision-free label pills, `changes.md` generator, and `result.json` emitter.
- `scripts/audit_relation_output.py`: 10-point deterministic auditor verifying contract files, PNG validity, target orientation, 100% node retention, 100% edge direction/polarity fidelity, zero overlaps, and canvas bounds.
- `references/`: `relation-layout-playbook.md`, `relations-schema.json`, `output-schema.json`.
- `examples/`: Synthetic walkthrough and sample input spec.

## Quick Usage
```bash
python3 -B scripts/inspect_relation_case.py --case-json /input/case.json --out /app/work/inspection.json --write-spec /app/work/diagram_spec.json
python3 -B scripts/render_relation_diagram.py --case-json /input/case.json --spec-json /app/work/diagram_spec.json --out-dir /app/output
python3 -B scripts/audit_relation_output.py --case-json /input/case.json --spec-json /app/work/diagram_spec.json --out-dir /app/output
```

## Boundaries & Limitations
- Relies strictly on `relations.json` and `task.md` for scientific relationships; never invents biological mechanisms or deletes nodes/labels to fit space.
- Primary Path A targets box-and-arrow flowcharts/mechanism diagrams; photographic or intricate anatomical raster scenes require an authorized generative image editor via Path B (`--fallback-image`).
