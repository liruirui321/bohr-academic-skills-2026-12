---
name: scientific-relation-diagram-reflow
version: 2.1.0
description: >-
  Scientific relation diagram arrow-direction correction and horizontal/vertical
  layout reflow skill (challenge-1233bebf, G02). Auto-discovers JSON/SVG/Mermaid
  specs, audits pre-reflow crossings/node overlaps/detached markers, routes clean
  port-snapped orthogonal edges + editable SVG + 2x PNG, and emits symmetric result.json.
---

# Scientific Relation Diagram Arrow Correction & Layout Reflow (`challenge-1233bebf`)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only implicit directories (e.g. `.DS_Store`). Keep inputs 100% read-only, work under `/app/work`, emit only contract deliverables (`figure.png`, `changes.md`, `/app/output/result.json` — zero unrequested sidecars in `/app/output/`), and never drop nodes or fabricate relationships.

---

## Step 1 — Inspect Case Inputs, Specs & Pre-Reflow Geometry

Run the inspector (omit `--input-dir` / `--case-json` to auto-discover):
```bash
python3 -B /skills/weekly-skill/scripts/inspect_relation_case.py \
  --out /app/work/inspection.json \
  --write-spec /app/work/diagram_spec.json
```
Verify in `/app/work/inspection.json` and `/app/work/diagram_spec.json`:
- `case_id`, `output_contract` paths (`figure.png`, `changes.md`), and `target_layout` (`vertical` portrait vs `horizontal` landscape, handling `"原图横版，改为竖版"` tie-breakers);
- Parsed nodes & directed edges from `relations.json`, `original.svg`, or Mermaid specs, `parse_warnings` for corrupt inputs, and `pre_audit` counts (`node_overlap`, `arrow_through_node`, `edge_crossing`, `reversed_or_detached_marker`).

---

## Step 2 — Reconcile `original.png` Visual Errors in `diagram_spec.json`

Inspect `original.png` alongside `task.md` and `/app/work/diagram_spec.json`:
1. Confirm every edge's exact `source -> target` direction and `arrow_type` (`activation`, `inhibition`, `dashed`, `bidirectional`, `feedback`) matches `relations.json` and `task.md`.
2. Annotate `original_error` and `status: "corrected"` on any edge that was reversed, misconnected, or convergent in the wrong direction in `original.png`.
3. Confirm optional `group` containers, `layer` hints, and `title` match inputs without dropping nodes/labels or inventing unverified biological mechanisms.

---

## Step 3 — Render Port-Snapped `figure.png`, Editable `diagram.svg`, `changes.md` & `result.json`

### Path A — Deterministic Layered Layout & Arrow Engine (Primary)
```bash
python3 -B /skills/weekly-skill/scripts/render_relation_diagram.py \
  --spec-json /app/work/diagram_spec.json \
  --out-dir /app/output \
  --work-dir /app/work
```
This renderer breaks feedback cycles cleanly, routes orthogonal elbows & outer back-edge corridors snapped to explicit boundary ports (`port_top`/`port_bottom`/`port_left`/`port_right`) without cutting interior nodes, offsets opposing edges (`±12 px`), draws `2x`-supersampled arrowheads (`->`, `-|`, `<->`) and collision-checked label pills, enforces `vertical` (`h > w`) or `horizontal` (`w > h`), writes editable `/app/work/diagram.svg` + `/app/work/render_manifest.json` cleanly outside `/app/output/`, and emits symmetric `/app/output/result.json` with pre/post telemetry.

### Path B — Image-Editing Fallback (Only When Raster Illustrations Must Be Kept)
Only if `capability_scope.json` authorizes generative image editing AND `original.png` contains photographic/artistic biological assets that cannot be rendered schematically: lock `/app/work/diagram_spec.json`, run the authorized editor preserving every node and arrow polarity, and register via `--fallback-image /app/work/edited_candidate.png` (honestly emitting `status: "partial"`).

---

## Step 4 — Run Non-Deadlocking 11-Point Geometric, SVG & Visual Audit

```bash
python3 -B /skills/weekly-skill/scripts/audit_relation_output.py \
  --spec-json /app/work/diagram_spec.json \
  --out-dir /app/output \
  --work-dir /app/work \
  --out /app/work/audit_report.json
```
- **Symmetric `result.json`**: Top-level keys MUST stay strictly `case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties` (never copy `output_contract` path specs as top-level keys); emit `status: "success"` and `uncertainties: []` on clean Path A renders, or `"partial"`/`"cannot_determine"` on corrupt/empty inputs.
- Resolve any validation failure (corrupt PNG/SVG, wrong orientation, dropped nodes, reversed/missing edge, wrong polarity, detached port, node/pill overlap, edge-node or fabricated edge-edge crossing claim, unrequested sidecars, blank node pixels, ungrounded `evidence`) until exit `0`.

References: [relation-layout-playbook.md](references/relation-layout-playbook.md) · [relations-schema.json](references/relations-schema.json) · [output-schema.json](references/output-schema.json).
