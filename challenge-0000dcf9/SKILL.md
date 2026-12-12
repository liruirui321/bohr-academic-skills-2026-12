---
name: scientific-figure-versioned-local-editor
version: 2.0.0
description: >-
  Scientific figure surgical local modification and continuous version
  protection skill (challenge-0000dcf9, G03). Auto-discovers input directories,
  pins exact base versions from versions.json, preserves prior confirmed edits
  across multi-round iterations, applies localized edits with bit-exact pixel
  locking outside target bboxes, and emits figure.png, before_after.png,
  changes.md, and symmetric result.json with zero unrequested sidecars.
---

# Scientific Figure Local Modification & Version Protection (G03)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only directories (e.g., `.DS_Store`). Work under `/app/work`, deliver `/app/output/figure.png`, `/app/output/before_after.png`, `/app/output/changes.md`, and symmetric `/app/output/result.json` (zero unrequested sidecars in `/app/output/`), and never fabricate unverified experimental details.

---

## Step 1 — Inspect Version Lineage, Base Pinning & Protected Scope

```bash
python3 -B /skills/weekly-skill/scripts/inspect_versioned_edit_case.py \
  --out /app/work/inspection.json \
  --write-plan /app/work/edit_plan.json
```
Verify in `/app/work/inspection.json`:
- Exact pinned `base_version` and `base_image` from `versions.json` and `task.md` (**never blindly default to `current.png` when `versions.json` pins a historical version such as `reference.png` or `v2.png`**);
- `reference_role` (`historical_base` vs `replacement_asset`) and any `excluded_versions` (`rejected` / `reverted` / `drifted`);
- All `prior_confirmed_edits` from earlier rounds and `protected_regions` that must remain bit-identical.

---

## Step 2 — Populate Verified Surgical `/app/work/edit_plan.json`

Visually inspect the pinned `base_image` (or `svg_dom`/`scene_dom` in `inspection.json`) alongside `task.md` and `reference.png`, then populate `edits[]` and any `locked_ids` in `/app/work/edit_plan.json`:
- `composite_crop`: Replace a local legend, panel, or object using `source_image` + `source_bbox` -> target `bbox` (`key_bg`, `feather_px` optional);
- `recolor`: Recolor a target object inside `bbox` or `target_ids` (`target_color` `#RRGGBB`, optional `source_color`) while preserving shading and panel background;
- `material_finish`: Apply local surface material (`metallic`/`glossy`/`matte`/`hatched`) strictly inside `bbox` or `target_ids`;
- `shape_replace`: Replace a schematic marker/swatch inside `bbox` or `target_ids` (`shape`, `target_color`, optional `label`);
- `text_update` / `attribute_edit`: Surgically update text or attributes on SVG/JSON `target_ids` without touching non-target nodes or `viewBox`/`<style>`;
- `restore_region`: Recover a protected region's exact pixels or SVG subtree from an earlier confirmed version (`source_image`);
- `apply_candidate_patch`: When `capability_scope.json` authorizes generative editing for complex organic edits, composite ONLY `bbox` from the candidate image onto the pinned `base_image`.

---

## Step 3 — Apply Surgical Edits, Freeze-Zone Guard & Deliverables

```bash
python3 -B /skills/weekly-skill/scripts/apply_local_versioned_edit.py \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output
```
This script saves a pre-edit rollback snapshot (`rollback_snapshot.*`), `version_diff_report.json`, and `edit_manifest.json` to `/app/work/`, pins `base_image`, executes localized raster or SVG/JSON DOM edits (`target_ids` + SHA-256 hash diff), blocks `locked_ids` mutations, hard-locks 100% of pixels outside `edit_bboxes`, verifies multi-round `v1->v2->v3` prior-edit hashes honestly, and emits `figure.png`, `before_after.png`, `changes.md`, and symmetric `result.json` (zero output sidecars).

---

## Step 4 — Run 12-Point Pixel-Invariance, DOM & Anti-Dishonesty Audit

```bash
python3 -B /skills/weekly-skill/scripts/audit_versioned_edit_output.py \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Resolve any non-zero exit (missing contract keys/files, unrequested output sidecars, corrupt XML/JSON, wrong `base_version`/`base_image`, dimension mismatch, pixel drift outside `edit_bboxes` or inside `protected_regions`, unauthorized non-target/locked DOM or `viewBox` mutation, zero-change no-op edits, or dishonest `prior_confirmed_edits` claims) until exit code `0`. Visually inspect `figure.png` and `before_after.png` before concluding.

For detailed pinning heuristics and compositing options, see [versioned-edit-playbook.md](references/versioned-edit-playbook.md).
