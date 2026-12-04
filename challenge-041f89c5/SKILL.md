---
name: topic-novelty-feasibility-evaluator
version: 2.0.0
description: >-
  Source-bound research topic formulation, prior-work comparability audit, novelty-vs-
  feasibility-vs-risk rubric scoring, and conditional feasibility evaluation skill
  (challenge-041f89c5, V2). Auto-discovers /input or workspace sources, tolerates missing
  case.json, computes explicit rubric scores bounded to local sources, and packages
  /app/output/result.json honoring live output_contract with non-deadlocking validation.
---

# 科研选题与创新性评估 | Research Topic, Novelty & Feasibility Evaluator (`challenge-041f89c5` V2)

Follow this **4-step deterministic pipeline** to evaluate research proposals against local prior works and resource constraints, writing **`/app/output/result.json`** while preserving `case_id` and dynamically honoring all live `output_contract` fields.

> **Core Integrity Rules / 核心底线 (可证伪 · 可比对 · 有边界 · 分前提)**:
> 1. **问题可证伪 (Falsifiable 5-Tuple)**: Decompose the proposal into `target_subject`, `key_variables`, `comparison_baseline`, `expected_claim`, and an explicit `falsification_condition`.
> 2. **文献可比矩阵 (Comparability Discipline)**: Never compare metrics across incompatible tasks/datasets blindly—explicitly mark `partially_comparable` or `incomparable` with `incomparable_reason`.
> 3. **局部创新性边界 (Local-Corpus Novelty)**: Assess novelty across `method_innovation`, `data_innovation`, `scenario_transfer`, and `conclusion_revision`. NEVER claim global novelty ("nobody has ever studied this") from a bounded local corpus.
> 4. **条件可行性与风险评分 (Conditional Feasibility & Risk)**: Audit all 5 prerequisites (`data`, `compute`, `experimental_setup`, `time_window`, `team_capability`), separating `verified_in_input` from `explicit_assumption` and `missing_or_blocked`, and report concrete `failure_risks[]`.

---

## Step 1 — Auto-Discover Proposal & Prior-Work Corpus (~1s)

Run the V2 topic proposal auditor (auto-discovers `/input`, `/app/input`, `./input`; tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_topic_proposal.py \
  --out /app/work/topic_audit.json \
  --md-out /app/work/topic_report.md
```
Inspect `/app/work/topic_audit.json`:
- `case_id` & live `output_contract` fields/files;
- `proposal_summary`, `declared_constraints`, `prior_works[]`, and `corpus_boundary` (`local_bounded_sources`).

---

## Step 2 — Run Novelty-vs-Feasibility-vs-Risk Rubric Scorer & Package Contract (<1s)

Run the deterministic `<1s` rubric scorer and contract packager:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/score_topic_rubric.py \
  --audit-json /app/work/topic_audit.json \
  --out /app/work/topic_rubric.json \
  --build-result \
  --out-dir /app/output
```
This computes explicit `rubric_scores` (`novelty_score`, `feasibility_score`, `risk_score`, `overall_recommendation`), aligns `prior_work_matrix`, classifies the 5 prerequisites, and writes `/app/output/result.json` honoring `case_id` and every `output_contract` field.

---

## Step 3 — Refine Falsification Condition, Conflicts & Evidence

Inspect `/app/output/result.json` and enrich where needed:
1. Sharpen `question_formulation.falsification_condition` with concrete metric thresholds grounded in the input proposal/task.
2. Verify `conflicting_evidence[]` captures opposing findings or metric incompatibilities across prior works.
3. Confirm `evidence[]` quotes exact `verbatim_excerpt` lines from `topic_audit.json`, and `uncertainties[]` transparently lists every unverified assumption or blocked prerequisite.

---

## Step 4 — Non-Deadlocking Validation & Clean Termination

Run the V2 validator once after finalizing `/app/output/result.json`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_topic_output.py \
  --audit-json /app/work/topic_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Review `warnings[]`—fix any genuine comparability or prerequisite gap in **at most one edit pass**, then terminate cleanly without retrying cosmetic warnings.
- **Exit 1 (`critical_errors` non-empty)**: Only occurs for missing/invalid `result.json`, empty deliverable, `case_id` mismatch (when present), missing `output_contract` field/file, or unreplaced placeholder (`TODO`/`TBD`). Fix and re-run once.

---

## Rubric Dimensions, Comparability & Status Reference

| Rubric Axis | Evaluated Factors | Guardrail |
| --- | --- | --- |
| `novelty_score` | `method_innovation`, `data_innovation`, `scenario_transfer`, `conclusion_revision` | Must stay bounded to `local_bounded_sources` |
| `feasibility_score` | `data`, `compute`, `experimental_setup`, `time_window`, `team_capability` | Unverified prerequisites cap feasibility as conditional |
| `risk_score` | Incomparable baselines, conflicting prior findings, missing prerequisites | Populate `failure_risks[]` & `conflicting_evidence[]` |
| `comparability_status` | `directly_comparable`, `partially_comparable`, `incomparable` | Non-comparable items require `incomparable_reason` |
| `prerequisites.*.status` | `verified_in_input`, `explicit_assumption`, `missing_or_blocked` | Any assumption/block requires `uncertainties[]` |

### Falsifiable 5-Tuple (`question_formulation`)
| Field | Requirement |
| --- | --- |
| `target_subject` | Exact system, population, or material studied |
| `key_variables` | Independent intervention, dependent metrics, controlled confounders |
| `comparison_baseline` | Named prior-work baseline (`PW-xxx`) |
| `expected_claim` | Quantified directional improvement hypothesis |
| `falsification_condition` | Explicit measurable outcome that refutes the hypothesis |

### Dynamic `output_contract` & Status Guide
- Always write `/app/output/result.json` with exact `case_id` (when present) and mirror every requested top-level key or file path.
- `status`: `success` (all 5 prerequisites verified in input, prior works aligned), `partial` (relies on explicit assumptions, local corpus caveats, or blocked prerequisites), `cannot_determine` / `failed` (missing/corrupted proposal).
- `overall_recommendation`: `proceed_with_verification` (low risk, aligned baselines), `conditional_hold` (>=3 explicit assumptions or high risk), `revise_scope` (blocked prerequisites or low novelty).
- References: [references/novelty-feasibility-taxonomy.json](references/novelty-feasibility-taxonomy.json), [references/topic-evaluation-playbook.md](references/topic-evaluation-playbook.md), [references/output-schema.json](references/output-schema.json), [references/config-schema.json](references/config-schema.json).

---

## Fast Execution Guardrails / 高效执行约束
1. Run `audit_topic_proposal.py` -> `score_topic_rubric.py --build-result` -> targeted refinement -> `validate_topic_output.py` once.
2. Stop immediately upon `valid: true` (`critical_errors == []`) to stay well under model request & time budgets.
3. Never retry cosmetic warnings in a loop; fix only critical schema/contract gaps or real comparability omissions.
