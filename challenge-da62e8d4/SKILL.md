---
name: paper-reproduction-verifier
version: 3.1.0
description: >-
  Source-bound paper reproduction and numerical method verification skill (challenge-da62e8d4).
  Dotfile-safe audit of seeds, hyperparameters, env/splits, and bounded candidate scripts;
  catches NaN/Inf divergence, verifies convergence order & tolerance sensitivity; packages /app/output/result.json.
---

# Paper Reproduction & Method Verifier (`challenge-da62e8d4`)

Follow this **4-step deterministic pipeline** to audit workspace completeness, run candidate numerical methods safely (bounded runtime), verify tolerances/convergence/NaN guards, and emit `/app/output/result.json` honoring `case_id` and `output_contract`.

> **Core Integrity Rules (找得齐 · 跑得对 · 对得上 · 讲得清)**:
> 1. **Completeness & Dotfile-Safe Provenance**: Hash non-hidden workspace files (`SHA-256`), capture runtime, and audit `seeds`, `hyperparameters`, `dataset_splits`, and `evaluation_scripts`. Never hash `.DS_Store` or hidden dotfiles.
> 2. **Per-Script Parameter Reconciliation**: Tag parameters (`explicit_in_paper`, `inferred_from_code`, `default_fallback`, `conflict_unresolved`) via AST/config extraction without cross-contaminating clean scripts.
> 3. **Tolerance, Convergence & NaN/Inf Guards**: Compute `abs_diff`, `rel_diff`, `within_tolerance`, `tolerance_sensitivity`, empirical convergence order, and `mean ± std`. Any `NaN`/`Inf` output MUST fail tolerance (`non_finite_detected: true`).
> 4. **Honest Status**: Set `status="success"` only when all artifacts are present and within tolerance; set `partial` or `cannot_determine` on missing code/data or failed tolerances—never fabricate executions.

## Step 1 — Inspect Workspace, Completeness & Run Candidates (`inspect_repro_workspace.py`)

Auto-discovers `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping dotfiles and capping candidate timeout (`<= 30s`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_repro_workspace.py \
  --out /app/work/repro_audit.json \
  --md-out /app/work/repro_report.md
```
Inspect `environment_snapshot`, `completeness_audit`, `parameter_mismatch_matrix[]`, `declared_missing_artifacts[]`, `parse_warnings[]`, and `execution_records[]`.

## Step 2 — Discrepancy Matrix, Stability & Contract Packager (`check_repro_discrepancy.py`)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/check_repro_discrepancy.py \
  --audit-json /app/work/repro_audit.json \
  --out /app/work/discrepancy_matrix.json \
  --build-result \
  --out-dir /app/output
```
Computes deterministic/multi-seed `metric_comparisons[]`, `tolerance_sensitivity`, `stability_diagnostics` (convergence order & conservation error), per-script `discrepancy_attributions[]`, and `/app/output/result.json`.

## Step 3 — Provenance & Scope Polish

Confirm `parameter_table[]` locators (`file#L..`), `discrepancy_attributions[]` specificity, and `evidence[]` verbatim excerpts; keep scratch files in `/app/work/` and never overclaim full PMLB or wet-lab runs.

## Step 4 — Non-Deadlocking Validation (`validate_repro_output.py`)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_repro_output.py \
  --audit-json /app/work/repro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit `0` (`valid: true`)**: Zero `critical_errors`; address genuine `warnings[]` once and stop cleanly.
- **Exit `1` (`critical_errors`)**: Missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` field/file, or `TODO`/`TBD`/`FIXME` placeholder.

## Discrepancy Taxonomy & References

| Discrepancy Code | Trigger |
| --- | --- |
| `hyperparameter_mismatch_or_default` | Script's own parameter diverges from paper/config (`file#L..`) |
| `stochastic_seed_variance` | Multi-seed `mean ± std` captures target within `2*std` near tight tolerance |
| `implementation_bug_or_divergence` | Params match yet metric fails tolerance, crashes, or emits `NaN`/`Inf` |
| `paper_underspecification` | Paper omits required seed/hyperparameter (`missing_seed` / `default_fallback`) |
| `environment_or_dependency_drift` / `data_split_or_preprocessing_diff` / `missing_original_artifact` | Runtime drift, split diff, or absent repo/data |

References: [discrepancy-taxonomy.json](references/discrepancy-taxonomy.json), [repro-verification-playbook.md](references/repro-verification-playbook.md), [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json).
