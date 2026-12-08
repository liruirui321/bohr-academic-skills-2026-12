---
name: methods-experiments-writer
version: 2.1.0
description: >-
  Reproducibility-grade Methods & Experiments academic writing skill
  (product-arena-05-64faa4a2, Writing 09). Runs a 6-axis completeness & fidelity
  audit across setup/apparatus, splits/preprocessing, baselines/controls,
  hyperparameters/seeds, metrics/stats, and ablation/compute budget; enforces exact
  numeric/unit/± parity; marks absent items not_reported_in_source without
  inventing defaults; and outputs clean /app/output/result.json.
---

# Methods & Experiments Section Writer (`product-arena-05-64faa4a2`)

Follow this **4-step deterministic protocol** to deliver an editable, source-grounded Methods & Experiments manuscript at **`/app/output/result.json`** (and any requested `.md`/`.tex` artifact) preserving `case_id` and every `output_contract` field.

> **Core Rules (写得全 · 写得准 · 做得着 · 说得住)**:
> 1. **6-Axis Completeness**: Cover `(1) experimental_setup/apparatus` (separate `train`/`validation`/`test`, hardware/apparatus, software versions), `(2) dataset_splits_and_preprocessing`, `(3) baselines_and_controls` (`equal_budget_status`), `(4) hyperparameters_and_seeds`, `(5) evaluation_metrics_and_stats`, `(6) ablation_and_compute_budget`.
> 2. **Exact Numeric / Unit / ± Parity**: Every number, unit, `±` interval, split ratio, seed, and hardware/software version must match `/input` logs/configs identically.
> 3. **Never Fabricate Missing Items**: Tag absent parameters as `not_reported_in_source` (never invent `lr=1e-4`, `seed=42`, or `AdamW`). Preserve cross-file conflicts as `conflict_detected` in `conflicts_and_gaps[]` and `author_confirmation_items[]`.
> 4. **Anti-Over-Partial**: Keep `status: "success"` on clean, complete cases; use `"partial"` only when conflicts, unreadable PDFs, or genuine reproducibility gaps remain.

## Step 1 — Extract Facts & Run 6-Axis Reproducibility Audit (~1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_experiment_facts.py \
  --out /app/work/extracted_facts.json \
  --md-out /app/work/extracted_facts.md
```
*(Auto-discovers `/input`, `/app/input`, `./input`; pass `--input-dir` if non-standard.)* Inspect `reproducibility_axes[]`, `parameter_candidates[]`, `missing_parameters[]` (`not_reported_in_source`), `conflicts[]`, `splits_detected[]`, `plus_minus_detected[]`, and `unreadable_files[]`.

## Step 2 — Draft Editable Methods & Experiments Section

Write submission-ready prose and tables to `/app/work/methods_draft.md` (or `.tex` if requested):
1. **Executable `method_steps[]`**: Order operations with `inputs`, `operation`, `outputs`, `stop_or_decision_condition`, and `source_locator`.
2. **Separated Protocols & Exact Parity**: Keep `train`, `validation`, and `test` distinct; mirror exact units, `±` tolerances, and values from `extracted_facts.json`.
3. **Honest Gaps & Concrete Limitations**: Disclose `conflicts[]` and `not_reported_in_source` items for author confirmation; replace boilerplate limitations with concrete failure scenarios.

## Step 3 — Package `/app/output/result.json` & Audit Draft Parity

Write `/app/output/result.json` (plus any file paths in `output_contract`; emit ZERO unrequested sidecars) with:
- `case_id`, all `output_contract` keys, `status` (`"success"` if clean & complete, `"partial"` if conflicts/missing reproducibility signals exist), `status_reason`, `evidence[]` (verbatim `/input` excerpts), and `uncertainties[]` (`[]` when `status="success"`).
- `result`: `draft_section`, `method_steps`, `experimental_setup`, `parameters` (`verified_from_source` | `conflict_detected` | `not_reported_in_source`), `datasets_and_splits`, `baselines_and_controls`, `reproducibility_and_limitations`, `conflicts_and_gaps`, `author_confirmation_items`.

Optionally verify draft parity directly before validation:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_experiment_facts.py \
  --draft /app/work/methods_draft.md --out /app/work/extracted_facts.json
```

## Step 4 — Non-Deadlocking Validation & Clean Termination

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_methods_output.py \
  --extracted-json /app/work/extracted_facts.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Review `warnings[]`—fix any genuine schema omission in at most one quick edit, then finish cleanly.
- **Exit 1 (`critical_errors` non-empty)**: Only fires on missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` field/file, placeholder text (`TODO`/`TBD`/`FIXME`), false `status="success"` despite conflicts, or numeric/unit/`±` drift / fabricated `not_reported_in_source` parameters.

## Reference Schemas

- Taxonomy & 6 axes: [element-taxonomy.json](references/element-taxonomy.json)
- Output contract: [output-schema.json](references/output-schema.json)
- Provenance rules & config: [methods-playbook.md](references/methods-playbook.md), [config-schema.json](references/config-schema.json)
