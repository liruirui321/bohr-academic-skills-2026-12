---
name: scientific-relation-diagram-reflow
version: 1.0.0
description: >-
  Scientific relation diagram arrow-direction correction and horizontal/vertical
  layout reflow skill (challenge-1233bebf, G02). Normalizes relations.json,
  fixes reversed/misrouted/convergent/inhibition arrows, reflows diagrams cleanly
  between horizontal and vertical orientations without dropping nodes or labels,
  audits 10 graph and collision checks, and emits figure.png, changes.md, and
  result.json.
---

# Scientific Relation Diagram Arrow Correction & Layout Reflow (G02)

Follow this 4-step workflow for every case (`/input/case.json`, `/input/original.png`, `/input/relations.json`, `/input/capability_scope.json`, `/input/task.md`). Always deliver actual generated `/app/output/figure.png`, `/app/output/changes.md`, and `/app/output/result.json`.

---

## Step 1 — Inspect Case Inputs, Relations Inventory & Target Orientation

Run the zero-dependency inspector to parse `/input/case.json`, `relations.json`, `task.md`, `capability_scope.json`, and `original.png`, and emit a canonical draft `/app/work/diagram_spec.json`:
```bash
python3 /skills/weekly-skill/scripts/inspect_relation_case.py \
  --case-json /input/case.json \
  --out /app/work/inspection.json \
  --write-spec /app/work/diagram_spec.json
```
Verify:
- `case_id` and every required artifact in `output_contract` (`figure.png`, `changes.md`);
- `target_layout` (`vertical` top-to-bottom portrait vs `horizontal` left-to-right landscape);
- Full node inventory (`node_count`) and directed edges (`source -> target`, `arrow_type`, `label`)—**NEVER drop nodes, labels, or qualifiers to save space**.

---

## Step 2 — Reconcile `original.png` Visual Errors & Lock Canonical `diagram_spec.json`

Inspect `original.png` together with `task.md` and `/app/work/diagram_spec.json`:
1. Confirm each edge's exact `source` -> `target` direction and `arrow_type` (`activation`, `inhibition`, `dashed`, `bidirectional`, `feedback`) matches `relations.json` and `task.md`.
2. Annotate `original_error` and `status: "corrected"` on any edge that was reversed, misconnected, or convergent in the wrong direction in `original.png`.
3. Confirm optional `group` boxes, `layer` hints, or `title` match `original.png` and `task.md` without inventing unverified scientific claims.

---

## Step 3 — Render Reflowed Diagram (`figure.png`), `changes.md`, and `result.json`

### Path A — Deterministic Layered Layout & Arrow Engine (Primary)
Run the supersampled `PIL` + `SVG` relation diagram renderer:
```bash
python3 /skills/weekly-skill/scripts/render_relation_diagram.py \
  --case-json /input/case.json \
  --spec-json /app/work/diagram_spec.json \
  --out-dir /app/output
```
This script:
1. Breaks feedback cycles cleanly for topological layering while routing back-edges and skip-layer edges along dedicated outer side corridors;
2. Distributes convergent/divergent edge ports across node borders and offsets opposing bidirectional edge pairs (`±12 px`) so arrowheads never stack or collide;
3. Draws crisp `2x`-supersampled arrowheads (`activation`, `inhibition` T-bar, `dashed`, `bidirectional`) and collision-checked white-backed edge label pills;
4. Enforces strict `vertical` (`height > width`) or `horizontal` (`width > height`) canvas orientation;
5. Writes `/app/output/figure.png`, `/app/output/changes.md`, `/app/output/render_manifest.json`, and `/app/output/result.json`.

### Path B — Image-Editing Fallback (Only When Raster Illustrations Must Be Preserved)
If `capability_scope.json` explicitly authorizes generative image editing AND `original.png` contains photographic/artistic biological assets that cannot be rendered schematically:
1. Lock `/app/work/diagram_spec.json` first;
2. Invoke the authorized image-editing tool with explicit instructions for every node, arrow direction (`source -> target`), arrow polarity (`->` vs `-|`), and target layout;
3. Register the verified output via `--fallback-image /app/work/edited_candidate.png` so `changes.md` and `result.json` record honest provenance without fabricating layout checks.

---

## Step 4 — Run 10-Point Relation Fidelity & Collision Audit

```bash
python3 /skills/weekly-skill/scripts/audit_relation_output.py \
  --case-json /input/case.json \
  --spec-json /app/work/diagram_spec.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Resolve any non-zero exit (missing contract fields, corrupt PNG, wrong horizontal/vertical orientation, dropped nodes, reversed or missing edges, mismatched arrow polarity, overlapping boxes/pills, or canvas overflow) until exit code `0`. Visually inspect `/app/output/figure.png` before concluding.

For layout geometry formulas, arrow polarity tables, and routing rules, see [relation-layout-playbook.md](references/relation-layout-playbook.md).
