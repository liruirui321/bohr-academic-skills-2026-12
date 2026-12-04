---
name: methods-experiments-writer
version: 2.0.0
description: >-
  Source-grounded Methods & Experiments academic writing skill (product-arena-05-64faa4a2,
  Writing 09, V2). Auto-discovers heterogeneous experiment configs/logs/code/drafts, builds a
  6-element Methods completeness checklist, verifies numeric parameter fidelity against raw
  sources, flags cross-file conflicts instead of guessing, and packages /app/output/result.json
  dynamically honoring live output_contract fields with non-deadlocking validation.
---

# 方法与实验章节写作 | Methods & Experiments Writer (`product-arena-05-64faa4a2` V2)

Follow this **4-step deterministic pipeline** to produce an editable, source-grounded Methods & Experiments deliverable at **`/app/output/result.json`** (plus any requested `.md`/`.tex` artifact) while preserving `case_id` and dynamically honoring all live `output_contract` fields.

> **Core Principles / 核心原则 (写得全 · 做得着 · 不编造)**:
> 1. **写得全 (6-Element Completeness)**: Cover `method_steps`, `experimental_setup` (separating `train`/`validation`/`test`, hardware, software, seeds), `parameters`, `datasets_and_splits`, `baselines_and_controls`, and concrete `reproducibility_and_limitations`.
> 2. **做得着 (Exact Provenance & Numeric Fidelity)**: Every hyperparameter, split ratio, seed, hardware spec, and software version must match extracted input sources (`file#locator`).
> 3. **冲突显式标 (Never Silent-Overwrite Conflicts)**: When config, code defaults, logs, and prose disagree (e.g., `lr=1e-4` vs `5e-5`), preserve both values in `conflicts_and_gaps[]` and `author_confirmation_items[]` rather than guessing one silently.
> 4. **缺项不补造 (Honest Missing Signals)**: Missing seeds, repeat counts, or hardware specs stay explicitly flagged in `uncertainties[]` and `missing_reproducibility_signals[]`.

---

## Step 1 — Auto-Discover Inputs & Build Completeness Checklist (~1s)

Run the V2 deterministic extractor (auto-discovers `/input`, `/app/input`, `./input`, or `.`; tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_experiment_facts.py \
  --out /app/work/extracted_facts.json \
  --md-out /app/work/extracted_facts.md
```
Inspect `/app/work/extracted_facts.json` for:
- `case_id` & live `output_contract` fields/paths;
- `completeness_checklist[]`: status (`present`, `partial`, `conflict`, `missing`) across all 6 core Methods elements;
- `parameter_candidates[]`, `conflicts[]`, `versions_detected[]`, `hardware_detected[]`, `splits_detected[]`, and `missing_reproducibility_signals[]`.

---

## Step 2 — Draft Editable Methods & Experiments Section

Write a clean, publication-ready Methods & Experiments section (`/app/work/methods_draft.md`, or `.tex` if requested) grounded strictly in `/app/work/extracted_facts.json`:
1. **Procedural Steps**: State inputs, operations, outputs, and stopping/decision rules in execution order.
2. **Dataset & Split Hygiene**: Report `train`, `validation`, and `test` partitions explicitly; never collapse val/test or invent missing split counts.
3. **Hyperparameters & Baselines**: Anchor every number/unit/seed to its `source_file#locator`; disclose any cross-file conflict transparently for author confirmation.
4. **Concrete Limitations**: Replace boilerplate ("more work is needed") with concrete failure modes tied to missing parameters/hardware/splits or dataset constraints.

---

## Step 3 — Verify Numeric Fidelity & Package Live Output Contract (<1s)

Run the `<1s` numeric fidelity checker and dynamic contract packager:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/check_methods_fidelity.py \
  --extracted-json /app/work/extracted_facts.json \
  --draft /app/work/methods_draft.md \
  --out /app/work/fidelity_report.json \
  --build-result \
  --out-dir /app/output
```
This deterministic step:
- Checks drafted parameter values against `extracted_facts.json` (`param_value_drifts`, `ungrounded_param_values`, `undisclosed_conflicts`).
- Writes `/app/output/methods_section.md` and `/app/output/result.json` with `case_id` and every field/file requested by the live `output_contract`.
- Refine `/app/output/result.json` if custom prose/tables from your draft should be mirrored into `result` or `deliverable`.

---

## Step 4 — Non-Deadlocking Validation & Clean Termination

Run the V2 validator once after finalizing `/app/output/result.json`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_methods_output.py \
  --extracted-json /app/work/extracted_facts.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Review `warnings[]`—fix any genuine numeric drift or missing conflict note in **at most one quick edit**, then terminate cleanly. Never loop on cosmetic warnings.
- **Exit 1 (`critical_errors` non-empty)**: Only fires for missing/invalid `result.json`, empty deliverable, `case_id` mismatch (when present), missing `output_contract` field/file, or unreplaced placeholder (`TODO`/`TBD`/`FIXME`). Fix and re-run once.

---

## Reference Schemas, 6-Element Checklist & Status Rules

| Element (`completeness_checklist`) | Required Grounded Details | Failure Mode Guarded |
| --- | --- | --- |
| `method_steps` | Ordered operations, inputs, outputs, stop/decision conditions | Skipping preprocessing or control logic |
| `experimental_setup` | Explicit `train`/`validation`/`test` splits, hardware, software versions | Collapsing val/test or unverified GPU/CUDA |
| `parameters` | Name, value, unit, component, `source_file#locator`, `verification_status` | Silent fallback or unflagged cross-file drift |
| `datasets_and_splits` | Sample counts, split ratios, inclusion/exclusion rules | Data leakage or fabricated split counts |
| `baselines_and_controls` | Baseline conditions, metrics, statistical criteria | Unfair comparison or cherry-picked baseline |
| `reproducibility_and_limitations` | Random seeds, repeat counts, concrete failure scenarios | Boilerplate limitations or fabricated seeds |

| Condition | Recommended `status` | Required Disclosure |
| --- | --- | --- |
| All 6 elements grounded, zero conflicts or missing signals | `success` | Full parameter provenance + `evidence[]` |
| Draft complete but cross-file conflicts or missing seeds/hardware exist | `partial` | Populate `conflicts_and_gaps[]`, `author_confirmation_items[]`, `uncertainties[]` |
| Core inputs unreadable or empty | `cannot_determine` / `failed` | Exact unreadable file path in `status_reason` |

- Dynamic `output_contract` rule: Always populate `/app/output/result.json` and mirror every key requested in `case.json["output_contract"]` (`deliverable`, `result`, `evidence`, `status`, `uncertainties`, or file paths like `methods_section.md`).
- Failure-mode handling: Never collapse `train/val/test` into a single number; never invent missing `random_seed` or hardware specs; explicitly preserve conflicting values across config/code/logs as `conflict_detected`.
- Details: [references/element-taxonomy.json](references/element-taxonomy.json), [references/methods-playbook.md](references/methods-playbook.md), [references/output-schema.json](references/output-schema.json), and [references/config-schema.json](references/config-schema.json).

---

## Fast Execution Guardrails / 高效执行约束
- Run `extract_experiment_facts.py` once, write `/app/work/methods_draft.md`, run `check_methods_fidelity.py --build-result`, and run `validate_methods_output.py` once.
- Do not spend extra turns polishing cosmetic warnings when `valid` is already `true` and all `output_contract` keys are satisfied.
