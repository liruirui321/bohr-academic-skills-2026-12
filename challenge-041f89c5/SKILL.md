---
name: topic-novelty-feasibility-evaluator
version: 2.1.0
description: >-
  Source-bound research topic formulation, prior-work comparability audit,
  4-axis novelty decomposition (problem/method/data/scale) with n-gram
  competitor overlap & overclaim guard, and conditional feasibility evaluation
  (challenge-041f89c5). Auto-discovers /input or workspace sources, honors live
  output_contract, and runs non-deadlocking validation.
---

# 科研选题与创新性评估 | Topic, Novelty & Feasibility Evaluator (`challenge-041f89c5`)

Execute this **4-step deterministic pipeline** to audit proposals against local prior works and write **`/app/output/result.json`**, preserving `case_id` and every live `output_contract` field/file.

> **Core Integrity Rules (可证伪 · 可比对 · 防虚高 · 分前提)**:
> 1. **Falsifiable 5-Tuple**: Decompose into `target_subject`, `key_variables`, `comparison_baseline`, `expected_claim`, and measurable `falsification_condition`.
> 2. **Comparability Discipline**: Compare task, metric, AND dataset before calling works `directly_comparable`; mark mismatches `partially_comparable` or `incomparable` with `incomparable_reason`.
> 3. **4-Axis Novelty & Overclaim Guard**: Decompose novelty across `problem`, `method`, `data`, and `scale`; run n-gram competitor overlap and trigger `novelty_inflation_guard` when prior art already covers the core claim. Never claim global novelty from a local corpus.
> 4. **Conditional Feasibility & Trade-Offs**: Audit `data`, `compute`, `experimental_setup`, `time_window`, `team_capability` (`verified_in_input` / `explicit_assumption` / `missing_or_blocked`) and emit `risk_feasibility_tradeoff_matrix`.

## Step 1 — Auto-Discover Proposal & Deduplicate Prior Works (~1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_topic_proposal.py \
  --out /app/work/topic_audit.json \
  --md-out /app/work/topic_report.md
```
Auto-discovers `/input`, `/app/input`, `./input`; parses structured/markdown proposals and deduplicates prior works across JSON/JSONL/CSV/TSV.

## Step 2 — Compute Overlap, 4-Axis Novelty & Trade-Off Matrix (<1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/score_topic_rubric.py \
  --audit-json /app/work/topic_audit.json \
  --out /app/work/topic_rubric.json \
  --build-result \
  --out-dir /app/output
```
Computes `competitor_overlap_analysis`, `novelty_decomposition`, `novelty_inflation_guard`, `risk_feasibility_tradeoff_matrix`, and writes `/app/output/result.json`.

## Step 3 — Targeted Refinement

Inspect `/app/output/result.json` and refine only if needed:
- Verify `question_formulation.falsification_condition` uses concrete thresholds from the input.
- Confirm `conflicting_evidence[]` captures both comparability gaps and finding contradictions.
- Confirm `evidence[]` quotes verbatim excerpts and `uncertainties[]` logs assumptions/blocks.

## Step 4 — Non-Deadlocking Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_topic_output.py \
  --audit-json /app/work/topic_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Fix real gaps from `warnings[]` in at most one pass, then stop.
- **Exit 1**: Fires only for missing/invalid `result.json`, empty payload, `case_id` mismatch, missing `output_contract`, or `TODO`/`TBD` placeholders.

## Status & Reference Guide

| Dimension | Values / Rules |
| --- | --- |
| `status` | `success` (all 5 prerequisites verified, prior works aligned); `partial` (assumptions/blocks/local caveats); `cannot_determine` / `failed` |
| `overall_recommendation` | `proceed_with_verification`, `conditional_hold` (>=3 assumptions or risk>=65), `revise_scope` (blocked or novelty<40) |
| `comparability_status` | `directly_comparable`, `partially_comparable`, `incomparable` (must provide `incomparable_reason`) |
| References | [novelty-feasibility-taxonomy.json](references/novelty-feasibility-taxonomy.json), [topic-evaluation-playbook.md](references/topic-evaluation-playbook.md), [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json) |

## Fast Execution Guardrails
1. Run `audit_topic_proposal.py` -> `score_topic_rubric.py --build-result` -> targeted refinement -> `validate_topic_output.py` once.
2. Stop immediately upon `valid: true` (`critical_errors == []`).
