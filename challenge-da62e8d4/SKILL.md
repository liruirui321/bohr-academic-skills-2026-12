---
name: paper-reproduction-verifier
version: 2.0.0
description: >-
  Source-bound paper reproduction and numerical method verification skill (challenge-da62e8d4, V2).
  Auto-discovers workspace inputs, snapshots runtime environments and SHA-256 hashes, AST-scans
  candidate scripts/configs for hyperparameter mismatches, executes candidate numerical methods under
  timeout, computes deterministic tolerance & discrepancy matrices, and packages /app/output/result.json
  dynamically honoring live output_contract fields with non-deadlocking validation.
---

# 论文复现与方法验证 | Paper Reproduction & Method Verifier (`challenge-da62e8d4` V2)

Follow this **4-step deterministic pipeline** on any reproduction case (`/input`, `/app/input`, or current workspace). Always write the final deliverable to **`/app/output/result.json`** while dynamically honoring every field in the live case's `output_contract` and preserving `case_id`.

> **Core Integrity Rules / 核心底线**:
> 1. **找得齐 (Complete Inventory & Honest Gaps)**: Record exact file SHA-256 hashes, Python/OS runtime snapshot, and any missing original datasets or author repositories in `missing_artifacts[]`—never fabricate or silently substitute missing assets.
> 2. **跑得对 (Code/Param Provenance & Safe Run)**: Reconcile Paper vs. Config vs. Code defaults via AST/config extraction; tag every hyperparameter as `explicit_in_paper`, `inferred_from_code`, `default_fallback`, or `conflict_unresolved`. Run supplied candidate scripts cleanly under timeout.
> 3. **对得上 (Tolerance Arithmetic)**: Compute exact `abs_diff = |observed - target|`, `rel_diff`, and `within_tolerance` against pre-registered `abs_tol`/`rel_tol`. Never mark `repro_verdict = "reproducible"` when tolerances fail or original artifacts are missing.
> 4. **讲得清 (Explicit Discrepancy Attribution)**: Map every deviation to concrete codes (`hyperparameter_mismatch_or_default`, `environment_or_dependency_drift`, `data_split_or_preprocessing_diff`, `implementation_bug_or_divergence`, `paper_underspecification`, `stochastic_seed_variance`, `missing_original_artifact`) grounded in real logs/locators.

---

## Step 1 — Auto-Discover Workspace, Extract Code Params & Run Candidates (~1s)

Run the V2 inspector (auto-discovers `/input`, `/app/input`, `./input`, or `.`; tolerates missing `case.json`; runs candidate `.py` scripts safely under `/app/work`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_repro_workspace.py \
  --out /app/work/repro_audit.json \
  --md-out /app/work/repro_report.md
```
*(If testing outside `/input`, pass `--input-dir <dir>` and `--work-dir <work>`.)*

Review `/app/work/repro_audit.json`:
- `case_id` and `output_contract`: exact keys/files required by the live case.
- `environment_snapshot`: Python version, platform, CPU count, and SHA-256 artifact hashes.
- `parameter_mismatch_matrix[]`: automated AST/config comparison flagging where code defaults diverge from paper/config values.
- `execution_records[]`: exit codes, durations, stdout/stderr tails, and parsed JSON metrics from each candidate script.
- `declared_missing_artifacts[]`: pre-declared missing original repositories, datasets, or synthetic organizer boundaries.

---

## Step 2 — Compute Deterministic Discrepancy Matrix & Attribute Root Causes (<1s)

Run the fast discrepancy analyzer on `/app/work/repro_audit.json`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/check_repro_discrepancy.py \
  --audit-json /app/work/repro_audit.json \
  --out /app/work/discrepancy_matrix.json \
  --build-result \
  --out-dir /app/output
```
This deterministic `<1s` step:
- Calculates exact `abs_diff`, `rel_diff`, and `within_tolerance` across all executed candidates vs. `target_metrics`.
- Links failed tolerance metrics to AST-detected `parameter_mismatch_matrix` entries or `missing_artifacts`.
- Scaffolds `/app/output/result.json` with `case_id` and every field requested in `output_contract`.

---

## Step 3 — Refine Provenance, Evidence & Discrepancy Explanations

Inspect `/app/output/result.json` and enrich (only where needed, using verified file/line/stdout locators from `repro_audit.json`):
1. **`parameter_table[]`**: Confirm every key hyperparameter has accurate `paper_value`, `code_value`, `effective_value`, `provenance`, and `source_locator`.
2. **`discrepancy_attributions[]`**: Verify each failed/divergent candidate explains *why* (e.g., default parameter fallback vs. equation difference vs. missing dataset) rather than generic boilerplate.
3. **`evidence[]` & `uncertainties[]`**: Anchor key claims to exact file/line/stdout excerpts; never claim full original author repo reproduction, physical wet-lab verification, or full PMLB reproduction when only synthetic/partial inputs exist.
4. **Live `output_contract` fidelity**: Ensure every key/path declared in `case.json`'s `output_contract` is populated at top level (or requested file path) alongside standard fields (`case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`).

---

## Step 4 — Run Non-Deadlocking Validation & Terminate Cleanly

Run the V2 validator once after finalizing `/app/output/result.json`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_repro_output.py \
  --audit-json /app/work/repro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: No `critical_errors`. Check `warnings[]`—fix any genuine math/provenance issue in at most **one quick polish pass**, then finish immediately. Never loop on cosmetic warnings.
- **Exit 1 (`critical_errors` non-empty)**: Only occurs for missing/invalid `result.json`, empty deliverable, `case_id` mismatch (when present), missing `output_contract` field/file, or unreplaced placeholder (`TODO`/`TBD`/`FIXME`). Fix the critical error and re-run once.

---

## Reference Resources, Discrepancy Taxonomy & Status Guide

| Discrepancy Code | When to Assign | Required Evidence |
| --- | --- | --- |
| `hyperparameter_mismatch_or_default` | Paper/config param differs from code default or AST-extracted fallback | `parameter_mismatch_matrix` locator (`file#L..`) |
| `environment_or_dependency_drift` | Python/OS/package difference alters numerical outcome | `environment_snapshot` & stderr/version diff |
| `data_split_or_preprocessing_diff` | Split ratio, normalization, or seed differs from paper specification | Input manifest / code split locator |
| `implementation_bug_or_divergence` | Equation, loss, or script crash diverges from paper method | Script traceback or equation line diff |
| `paper_underspecification` | Paper omits required hyperparam/seed/protocol step | Missing section locator + `default_fallback` tag |
| `stochastic_seed_variance` | Minor variance across seeds within/near tolerance bounds | Seed table & variance notes |
| `missing_original_artifact` | Original dataset/author repo absent (synthetic bounded run) | `missing_artifacts[]` & `uncertainties[]` |

### Dynamic `output_contract` Mapping / 动态输出契约对齐
- Always write `/app/output/result.json` with `case_id` copied verbatim from `case.json` (when present).
- Inspect `case.json["output_contract"]`: mirror every requested top-level key (`deliverable`, `result`, `evidence`, `status`, `uncertainties`, or custom fields) AND write any `type="path"` artifact under `/app/output/`.
- Never fabricate missing original repositories, physical wet-lab validations, or full PMLB benchmark claims when executing organizer-supplied synthetic test scripts.

- Discrepancy codes & status semantics: [references/discrepancy-taxonomy.json](references/discrepancy-taxonomy.json) and [references/repro-verification-playbook.md](references/repro-verification-playbook.md).
- Output & runtime schema: [references/output-schema.json](references/output-schema.json) and [references/config-schema.json](references/config-schema.json).
- Status rules: `success` (all targets within tolerance, zero missing original artifacts), `partial` (candidate outputs produced with tolerance failures or missing original artifacts explicitly listed), `cannot_determine` (no runnable/comparable targets or unreadable inputs), `failed` (corrupted input payload).
