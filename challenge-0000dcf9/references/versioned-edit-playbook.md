# Versioned Local Figure Editing & Continuity Protection Playbook (G03)

## 1. Base Version Pinning Rules (`versions.json`)
Never blindly default to `current.png`. Always resolve the pinned base image in this strict order:
1. Explicit field in `versions.json`: `target_base_file`, `pinned_base_image`, `base_image`, `selected_file`, or `base_version` / `target_version` matched against `versions[]` / `history[]`.
2. Explicit directive in `task.md` (e.g., "基于历史版本 `v2` / `reference.png` 修改，不要基于 `current.png`", or conversely "在 `current.png` 基础上继续修改，参考 `reference.png` 中的新图例").
3. Distinguish the dual roles of `reference.png`:
   - **`historical_base`**: `reference.png` is the pinned base canvas (e.g., recovering an earlier confirmed branch before `current.png` drifted);
   - **`replacement_asset`**: `current.png` (or another version) is the base canvas, while `reference.png` supplies the replacement legend, swatch, or component texture!

## 2. Continuous Multi-Round Edit Inheritance
- Extract every `prior_confirmed_edit` from `versions.json` (round number, description, optional `bbox`).
- Verify those edits already exist on the pinned `base_image`; if `base_image` is missing a confirmed edit from an intermediate version file (`v1.png`, `v2.png`), restore that region via `restore_region` before applying the new round's edit.
- Record every inherited confirmed edit in `changes.md` and `result.json` (`prior_confirmed_edits_preserved: true`).

## 3. Surgical Masking & Zero-Drift Compositing
- **Hard Pixel Lock Outside Edit Bboxes**: All pixels strictly outside the union of declared `edits[].bbox` MUST be copied bit-for-bit from the pinned `base_image` (`pixel_invariance_outside_edit_pct = 100.0%`, `outside_changed_pixels = 0`).
- **Operation Selection**:
  - `composite_crop`: Copy sub-region from `reference.png` or asset PNG into target `bbox` with aspect-aware `LANCZOS` scaling and optional solid-background keying / feathered border blend (`feather_px`).
  - `recolor`: Hue/color shift targeting foreground object pixels inside `bbox` while keeping local luminance shading and clean edges intact.
  - `material_finish`: Adjust local contrast, specular highlight, matte smoothing, or subtle cross-hatch/grain inside `bbox` without altering background pixels.
  - `shape_replace`: Sample border background color cleanly and render a 2x-supersampled geometric shape (`rounded_rect`, `circle`, `ellipse`, `diamond`, `legend_swatch`) inside `bbox`.
  - `restore_region`: Copy exact pixels from a specified historical version image (`vK.png`) into `bbox` to undo unintended drift.
  - `apply_candidate_patch`: If Path B (generative image editor) is authorized by `capability_scope.json` for complex semantic edits, crop ONLY the edited `bbox` from the generated image and composite onto the pinned `base_image` so protected areas never drift.

## 4. Mandatory Deliverables
1. `/app/output/figure.png` — Exact `(W, H)` matching pinned `base_image`.
2. `/app/output/before_after.png` — Side-by-side comparison strip (`BEFORE` pinned base vs `AFTER` modified figure) with callout boxes on target regions and zoomed crop insets.
3. `/app/output/changes.md` — Version lineage table (pinned base, excluded/reverted version, inherited prior edits, current local edits, pixel-invariance proof).
4. `/app/output/result.json` — Satisfying `case_id` and every key in `output_contract`.
