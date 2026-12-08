---
name: paper-reproduction-verifier
version: 3.0.0
description: >-
  Source-bound paper reproduction and numerical method verification skill (challenge-da62e8d4).
  Audits seeds, hyperparameters, env/hardware, dataset splits, and candidate scripts; runs safe
  comparisons with tolerance arithmetic and multi-seed variance bounds; packages /app/output/result.json.
---

# 论文复现与方法验证 | Paper Reproduction & Method Verifier (`challenge-da62e8d4`)

Follow this **4-step deterministic pipeline** to audit workspace completeness, run candidate methods safely, compute tolerance & variance checks, and emit `/app/output/result.json` honoring `case_id` and live `output_contract`.

> **Core Integrity Rules (找得齐 · 跑得对 · 对得上 · 讲得清)**:
> 1. **Completeness & Provenance Audit**: Record SHA-256 hashes, Python/OS runtime, `seeds`, `hyperparameters`, `dataset_splits`, and `evaluation_scripts`; cleanly separate `missing_hyperparameter` / `missing_code` / `missing_seed` / `missing_original_artifact` from solved runs.
> 2. **Per-Script Parameter Reconciliation**: Tag hyperparameters as `explicit_in_paper`, `inferred_from_code`, `default_fallback`, or `conflict_unresolved` via AST/config extraction without cross-contaminating clean scripts.
> 3. **Tolerance Arithmetic & Variance Bounds**: Compute exact `abs_diff`, `rel_diff`, and `within_tolerance`, plus `mean ± std` across multi-seed runs (`stochastic_seed_variance` vs `deterministic_discrepancy`).
> 4. **Honest Status**: Set `status="success"` only when all artifacts are present and within tolerance; set `partial` or `cannot_determine` when artifacts/code are missing or tolerances fail—never hallucinate script execution.

## Step 1 — Inspect Workspace, Completeness & Run Candidates (~1s)

Auto-discovers `/input`, `/app/input`, `./input`, or `.` (tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_repro_workspace.py \
  --out /app/work/repro_audit.json \
  --md-out /app/work/repro_report.md
```
Review `environment_snapshot`, `completeness_audit`, `parameter_mismatch_matrix[]`, `declared_missing_artifacts[]`, and `execution_records[]`.

## Step 2 — Discrepancy Matrix & Contract Packager (<1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/check_repro_discrepancy.py \
  --audit-json /app/work/repro_audit.json \
  --out /app/work/discrepancy_matrix.json \
  --build-result \
  --out-dir /app/output
```
Computes deterministic and multi-seed `metric_comparisons[]`, per-script `discrepancy_attributions[]`, and `/app/output/result.json` mirroring live `output_contract`.

## Step 3 — Targeted Provenance & Evidence Polish

Confirm `parameter_table[]` locators (`file#L..`), `discrepancy_attributions[]` specificity, and `evidence[]` verbatim excerpts; verify no overclaims of full external PMLB or wet-lab runs.

## Step 4 — Non-Deadlocking Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_repro_output.py \
  --audit-json /app/work/repro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`; address any genuine `warnings[]` in at most one pass, then stop cleanly.
- **Exit 1 (`critical_errors` non-empty)**: Only on missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` field/file, or `TODO`/`TBD`/`FIXME` placeholder.

## Discrepancy Taxonomy & References

| Discrepancy Code | Trigger |
| --- | --- |
| `hyperparameter_mismatch_or_default` | Script's own parameter diverges from paper/config (`file#L..`) |
| `stochastic_seed_variance` | Multi-seed `mean ± std` captures target within `2*std` near tight tolerance |
| `implementation_bug_or_divergence` | Params match yet metric fails tolerance or candidate crashes |
| `paper_underspecification` | Paper omits required seed/hyperparameter (`missing_seed` / `default_fallback`) |
| `environment_or_dependency_drift` / `data_split_or_preprocessing_diff` / `missing_original_artifact` | Runtime drift, split diff, or absent repo/data |

References: [references/discrepancy-taxonomy.json](references/discrepancy-taxonomy.json), [references/repro-verification-playbook.md](references/repro-verification-playbook.md), [references/output-schema.json](references/output-schema.json), [references/config-schema.json](references/config-schema.json).

## Fast Execution Guardrails
1. Run `inspect_repro_workspace.py` once to snapshot env, audit completeness, and execute candidates.
2. Run `check_repro_discrepancy.py --build-result` to compute tolerance/variance verdicts and `/app/output/result.json`.
3. Optionally enrich explanations, then run `validate_repro_output.py` once and terminate when `valid: true`.
