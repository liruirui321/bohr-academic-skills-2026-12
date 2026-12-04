---
name: scientific-figure-versioned-local-editor
version: 1.0.0
description: >-
  Scientific figure surgical local modification and continuous version
  protection skill (challenge-0000dcf9, G03). Pins exact base versions from
  versions.json, preserves prior confirmed edits across multi-round iterations,
  applies localized object color/material/shape/asset replacements with bit-exact
  pixel locking on untouched regions, generates before_after.png and changes.md,
  and runs a 10-point invariance and contract auditor.
---

# Scientific Figure Local Modification & Version Protection (G03)

Follow this 4-step workflow for every case (`/input/case.json`, `/input/current.png`, `/input/reference.png`, `/input/versions.json`, `/input/capability_scope.json`, `/input/task.md`). Always deliver actual `/app/output/figure.png`, `/app/output/before_after.png`, `/app/output/changes.md`, and `/app/output/result.json`.

---

## Step 1 — Inspect Version Lineage, Base Pinning & Protected Scope

Run the inspector into `/app/work/inspection.json` and emit a draft `/app/work/edit_plan.json`:
```bash
python3 /skills/weekly-skill/scripts/inspect_versioned_edit_case.py \
  --case-json /input/case.json \
  --out /app/work/inspection.json \
  --write-plan /app/work/edit_plan.json
```
Verify:
- Exact pinned `base_version` and `base_image` from `versions.json` and `task.md` (**NEVER blindly assume `current.png` when `versions.json` pins a historical version such as `reference.png` or `v2.png`**);
- `reference_role` (`historical_base` vs `replacement_asset`—e.g. legend or material swatch);
- All `prior_confirmed_edits` from earlier rounds and `protected_regions` that MUST remain intact.

---

## Step 2 — Build Verified Surgical `/app/work/edit_plan.json`

Visually inspect the pinned `base_image` (and `reference.png` / `current.png`) alongside `task.md`, then populate `edits[]` in `/app/work/edit_plan.json`:
- `composite_crop`: Replace a local legend, panel, or object using `source_image` (`reference.png` or asset PNG) + `source_bbox` -> target `bbox` (`key_bg: true` optional, `feather_px` optional);
- `recolor`: Recolor an object inside `bbox` (`target_color` hex `#RRGGBB`, optional `source_color`) while preserving shading luminance and panel background;
- `material_finish`: Change local surface material (`metallic`/`glossy`/`matte`/`hatched`) strictly inside `bbox`;
- `shape_replace`: Replace a schematic icon/marker inside `bbox` (`shape`, `target_color`, optional `label`);
- `restore_region`: Recover a protected region's exact pixels from an earlier confirmed version image (`source_image`);
- `apply_candidate_patch`: If Path B (generative editor) is authorized in `capability_scope.json` for complex organic textures/shapes, crop ONLY `bbox` from the generated candidate image onto the pinned `base_image` so outside regions stay bit-identical.

---

## Step 3 — Apply Surgical Edits, Pixel Lock & Generate Comparison Artifacts

```bash
python3 /skills/weekly-skill/scripts/apply_local_versioned_edit.py \
  --case-json /input/case.json \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output
```
This script:
1. Opens the pinned `base_image` (never an unpinned wrong branch);
2. Applies only the declared `edits[]` inside their `bbox` masks and hard-locks 100% of pixels outside `edit_bboxes` to the pinned `base_image`;
3. Saves `/app/output/figure.png` with exact `(width, height)` matching `base_image`;
4. Generates side-by-side `/app/output/before_after.png` highlighting target vs protected regions;
5. Writes `/app/output/changes.md` (lineage + prior edits + current edits + invariance metrics), `/app/output/edit_manifest.json`, and `/app/output/result.json`.

---

## Step 4 — Run 10-Point Pixel-Invariance & Lineage Audit

```bash
python3 /skills/weekly-skill/scripts/audit_versioned_edit_output.py \
  --case-json /input/case.json \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Resolve any non-zero exit (missing contract files, wrong `base_version`/`base_image`, dimension mismatch, any unintended pixel drift outside `edit_bboxes` or inside `protected_regions`, zero-change no-op edits, or missing `prior_confirmed_edits`) until exit code `0`. Visually inspect `figure.png` and `before_after.png` before finishing.

For detailed pinning heuristics and compositing options, see [versioned-edit-playbook.md](references/versioned-edit-playbook.md).
