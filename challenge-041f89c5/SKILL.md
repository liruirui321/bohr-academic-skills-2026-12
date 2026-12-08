---
name: topic-novelty-feasibility-evaluator
version: 2.2.0
description: >-
  Source-bound research topic formulation, prior-work comparability audit,
  evidence-grounded 3-axis scoring (Novelty / Technical Feasibility / Impact)
  with verbatim overlap (similarity, method_overlap, differentiator),
  counter-evidence & assumption vulnerability flags, and comparative ranking
  (challenge-041f89c5). Auto-discovers /input, honors live output_contract,
  and runs non-deadlocking validation.
---

# 科研选题与创新性评估 | Topic, Novelty & Feasibility Evaluator (`challenge-041f89c5`)

Execute this **4-step deterministic pipeline** to audit proposals against local prior works and write **`/app/output/result.json`**, preserving `case_id` and every live `output_contract` field/file.

> **Core Integrity Rules (可证伪 · 可比对 · 防虚高 · 分前提)**:
> 1. **Falsifiable 5-Tuple**: Decompose into `target_subject`, `key_variables`, `comparison_baseline`, `expected_claim`, and measurable `falsification_condition`. Flag `UNSPECIFIED_IN_PROPOSAL` if baseline is omitted.
> 2. **Comparability Discipline**: Anchor to proposal task/metric/dataset before calling works `directly_comparable`; mark mismatches `partially_comparable` or `incomparable` with `incomparable_reason`.
> 3. **3-Axis Scoring & Verbatim Overlap**: Score `novelty_score`, `technical_feasibility_score`, and `impact_score` against explicit `rubric_anchors`; emit `similarity`, `method_overlap`, `differentiator`, `verbatim_prior_excerpt`, and trigger `novelty_inflation_guard` when prior art covers the core claim.
> 4. **Counter-Evidence, Assumptions & Ranking**: Audit all 5 prerequisites (`verified_in_input` / `explicit_assumption` / `missing_or_blocked`), emit `counter_evidence_flags`, `assumption_vulnerability_flags`, and `comparative_ranking` citing `closest_prior_work_ids` strictly from `/input`.

## Step 1 — Auto-Discover Proposal & Deduplicate Prior Works (~1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_topic_proposal.py \
  --out /app/work/topic_audit.json \
  --md-out /app/work/topic_report.md
```
Auto-discovers `/input`, `/app/input`, `./input`; extracts structured & prose proposal fields/constraints and deduplicates prior works across JSON/JSONL/CSV/TSV.

## Step 2 — Score 3-Axis Rubric, Overlap & Comparative Ranking (<1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/score_topic_rubric.py \
  --audit-json /app/work/topic_audit.json \
  --out /app/work/topic_rubric.json \
  --build-result \
  --out-dir /app/output
```
Computes `competitor_overlap_analysis`, `novelty_decomposition`, `novelty_inflation_guard`, `counter_evidence_flags`, `assumption_vulnerability_flags`, `comparative_ranking`, and writes `/app/output/result.json`.

## Step 3 — Targeted Refinement

Inspect `/app/output/result.json` and refine only if needed:
- Verify `question_formulation.falsification_condition` uses concrete thresholds from `/input`.
- Confirm `counter_evidence_flags[]` and `conflicting_evidence[]` capture contradictions and comparability gaps.
- Confirm clean topics with all 5 prerequisites verified yield `status="success"` and zero spurious uncertainties.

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
| `status` | `success` (all 5 prerequisites verified, zero spurious uncertainties); `partial` (assumptions/blocks/local caveats); `cannot_determine` / `failed` |
| `overall_recommendation` | `proceed_with_verification`, `conditional_hold` (>=3 assumptions or risk>=65), `revise_scope` (blocked or novelty<40) |
| `comparability_status` | `directly_comparable`, `partially_comparable`, `incomparable` (must provide `incomparable_reason`) |
| References | [novelty-feasibility-taxonomy.json](references/novelty-feasibility-taxonomy.json), [topic-evaluation-playbook.md](references/topic-evaluation-playbook.md), [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json) |

## Fast Execution Guardrails
1. Run `audit_topic_proposal.py` -> `score_topic_rubric.py --build-result` -> targeted refinement -> `validate_topic_output.py` once.
2. Stop immediately upon `valid: true` (`critical_errors == []`).
