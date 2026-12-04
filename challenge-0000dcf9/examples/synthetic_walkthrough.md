# Synthetic G03 Walkthrough

1. Run `inspect_versioned_edit_case.py` on `/input/case.json` to inspect `versions.json`, confirm whether `reference.png` is the pinned historical base (`historical_base`) or a replacement legend asset (`replacement_asset`), and extract `prior_confirmed_edits`.
2. Populate `/app/work/edit_plan.json` with exact target `bbox` and action (`composite_crop`, `recolor`, `material_finish`, `shape_replace`, `restore_region`, or `apply_candidate_patch`).
3. Run `apply_local_versioned_edit.py` to generate `/app/output/figure.png`, `/app/output/before_after.png`, `/app/output/changes.md`, and `/app/output/result.json` with 100% outside-edit pixel invariance.
4. Run `audit_versioned_edit_output.py` until exit code `0` confirms zero protected-region drift and full contract compliance.
