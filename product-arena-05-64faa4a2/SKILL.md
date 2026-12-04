---
name: methods-experiments-writer
version: 1.0.0
description: >-
  Source-grounded Methods & Experiments academic writing skill (product-arena-05-64faa4a2,
  Writing 09). Extracts parameters, steps, dataset splits, baselines, hardware/software
  versions, and seeds from configs, code, logs, and notes; detects cross-file value
  conflicts; drafts editable Markdown/LaTeX Methods & Experiments sections with strict
  parameter-to-source provenance; and flags missing reproducibility items and concrete
  failure scenarios without fabricating missing values.
---

# Methods & Experiments Section Writer (`product-arena-05-64faa4a2`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied configs, code, experiment logs, data manifests, or partial drafts). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never invent missing parameters, seeds, splits, or baseline conditions.

---

## Step 1 — Inventory Input Boundary & Extract Deterministic Experiment Facts

Run the zero-dependency extractor first to inspect `/input`:
```bash
python3 -B /skills/weekly-skill/scripts/extract_experiment_facts.py \
  --input-dir /input \
  --out /app/work/extracted_facts.json \
  --md-out /app/work/extracted_facts.md
```
Confirm from `/app/work/extracted_facts.json`:
- `case_id`, `output_contract`, target venue/language/format constraints in `task.md` and `case.json`.
- `parameter_candidates[]`, `conflicts[]` (e.g., config vs log vs draft disagreements), `versions_detected[]`, `hardware_detected[]`, `splits_detected[]`, and `missing_reproducibility_signals[]`.
- Any unreadable or PDF files flagged in `unreadable_files[]`.

---

## Step 2 — Structure the Six Core Elements (写得全 · 做得着)

Build structured records covering all 6 required elements (see [element-taxonomy.json](references/element-taxonomy.json)):
1. **`method_steps[]`**: Ordered executable sequence (`step_id`, `operation`, `inputs`, `outputs`, `stop_or_decision_condition`, `source_locator`). Never collapse multi-stage operations into a single sentence.
2. **`experimental_setup`**: Separate `train`, `validation`, and `test` protocols explicitly, plus `environment` (hardware, OS/Python/framework/CUDA versions) and `seeds_and_repeats` (`random_seeds`, `repeat_count`).
3. **`parameters[]`**: Complete parameter table (`name`, `value`, `unit`, `target_component`, `source_file`, `locator`, `verification_status`). Prose values must match the table identically.
4. **`datasets_and_splits[]`**: Dataset name, exact version/snapshot, size, preprocessing, split ratios/randomization, and subset roles.
5. **`baselines_and_controls[]`**: Each baseline's name, implementation/version, `equal_budget_status`, evaluation metrics, and statistical tests.
6. **`reproducibility_and_limitations`**: Executable reproduction checklist (code version, environment, CLI command, data access) and concrete failure scenarios (`limitations[]`) tied to specific regimes—never generic boilerplate.

---

## Step 3 — Resolve or Surface Cross-Source Conflicts & Gaps (写得准 · 说得住)

1. **Zero fabrication**: Never insert "typical" values (e.g., `seed=42`, `lr=1e-4`, `AdamW`) unless directly observed in `/input`.
2. **Conflict handling**: Whenever `config` vs `code` vs `log` vs `draft` disagree, preserve both values in `conflicts_and_gaps[]`, mark the parameter `verification_status: "conflict_detected"`, and add an actionable prompt in `author_confirmation_items[]`.
3. **Missing reproducibility**: Record missing seeds, repeat counts, dataset versions, hardware specs, or baseline budgets in both `conflicts_and_gaps[]` and `uncertainties[]` with `manual_review_target`.

---

## Step 4 — Draft Editable Manuscript Section & Assemble `/app/output/result.json`

Write `/app/output/result.json` (plus any editable `.md` / `.tex` files required by `output_contract` or `draft_section.output_file`) containing:
- `case_id` and all `output_contract` fields.
- `result`: `draft_section`, `method_steps`, `experimental_setup`, `parameters`, `datasets_and_splits`, `baselines_and_controls`, `reproducibility_and_limitations`, `conflicts_and_gaps`, `author_confirmation_items`.
- `evidence[]`: Verbatim provenance excerpts grounded in `/input` files (`element_id`, `source_document_id`, `locator`, `verbatim_excerpt`).
- `status`: `"success"`, `"partial"`, `"cannot_determine"`, or `"failed"` with honest `status_reason` (`"partial"` whenever conflicts or missing reproducibility items remain for author confirmation).
- `uncertainties[]`: Explicit gaps, conflicts, and `manual_review_target`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_methods_output.py \
  --case-json /input/case.json \
  --extracted-json /app/work/extracted_facts.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (missing `case_id`/`output_contract` file, unseparated train/val/test, dropped cross-source conflict, generic boilerplate limitation, ungrounded `verbatim_excerpt`, false `"success"` status when conflicts exist, or placeholder text) until exit code `0`.

For detailed guidelines and edge-case rules, read [methods-playbook.md](references/methods-playbook.md).
