# Scientific Figure Surgical Local Modification & Version Protection (`challenge-0000dcf9` / G03)

Reusable Harbor/DSH skill for localized scientific figure editing (color, material, shape, or legend/asset replacement) with strict base-version pinning (`versions.json`), multi-round confirmed-edit preservation, bit-exact pixel locking on protected regions, automated `before_after.png` comparison strips, and `changes.md` lineage logging.

## Structure
- `SKILL.md`: 4-step Harbor agent workflow (`inspect` -> `edit_plan` -> `apply & lock` -> `10-point audit`).
- `scripts/inspect_versioned_edit_case.py`: Auto-discovers input directories (skipping empty/hidden-only dirs), resolves pinned `base_version` and `base_image`, identifies `reference.png` role, and extracts `prior_confirmed_edits` & `protected_regions`.
- `scripts/apply_local_versioned_edit.py`: Applies localized edits (`composite_crop`, `recolor`, `material_finish`, `shape_replace`, `restore_region`, `apply_candidate_patch`) with C-speed bit-exact pixel lock outside `edit_bboxes`, builds `before_after.png`, `changes.md`, and symmetric `result.json` (with `edit_manifest.json` written to `work/`, zero output sidecars).
- `scripts/audit_versioned_edit_output.py`: 10-point deterministic auditor checking contract files, zero sidecars, base-version fidelity, zero outside-edit pixel drift, effective target modification, and prior edit continuity.
- `references/`: `versioned-edit-playbook.md`, `edit-plan-schema.json`, `output-schema.json`.
- `examples/` & `tests/`: Synthetic walkthrough, sample plan JSON, and `pytest` verification suite.

## Quick Usage
```bash
python3 -B scripts/inspect_versioned_edit_case.py --out /app/work/inspection.json --write-plan /app/work/edit_plan.json
python3 -B scripts/apply_local_versioned_edit.py --plan-json /app/work/edit_plan.json --out-dir /app/output
python3 -B scripts/audit_versioned_edit_output.py --plan-json /app/work/edit_plan.json --out-dir /app/output
```

## Boundaries & Limitations
- Focuses on object-level local visual edits and multi-round version protection (bulk bilingual text reflow belongs to G04).
- Never fabricates experimental microscopy/spectroscopy details outside authorized replacement assets or local style/color/shape operations.
