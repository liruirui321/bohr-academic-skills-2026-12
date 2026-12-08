---
name: topic-novelty-feasibility-evaluator
version: 2.1.0
description: >-
  Source-bound research topic formulation, prior-work comparability audit, 4-axis
  novelty decomposition, overclaim guard, counter-evidence preservation, and
  conditional feasibility evaluator (challenge-041f89c5). Resiliently discovers
  [explicit, /input, /app/input, ./input, ./materials, .] without failing on missing
  /input or case.json, and emits symmetric result.json with non-deadlocking validation.
---

# 科研选题与创新性评估 | Topic, Novelty & Feasibility Evaluator (`challenge-041f89c5`)

Run this 4-step deterministic pipeline to evaluate research proposals against local prior works and constraints, writing `/app/output/result.json` with exact `case_id` and `output_contract` compliance.

> **Core Integrity Rules**:
> 1. **Falsifiable 5-Tuple**: Extract `target_subject`, `key_variables`, `comparison_baseline` (with explicit fallback rules when omitted), `expected_claim`, and numeric `falsification_condition`.
> 2. **Comparability Discipline**: Mark `partially_comparable` on metric OR dataset mismatch and `incomparable` on task mismatch, with `incomparable_reason`.
> 3. **4-Axis Novelty & Overclaim Guard**: Decompose `problem/method/data/scale`, detect n-gram/concept paraphrases (`novelty_inflation_guard`), and never claim global novelty from `local_bounded_sources`.
> 4. **Counter-Evidence, Feasibility & Acronym Isolation**: Preserve negative/conflicting findings (`Prior-B`, opposing `PW-*`), audit 5 prerequisites (`data`, `compute`, `experimental_setup`, `time_window`, `team_capability`), and isolate local acronyms (`EIS`, `AMR`, `MIA`) without external guessing.

---

## Step 1 — Audit Proposal, Prior Works & Acronyms (~1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_topic_proposal.py \
  --out /app/work/topic_audit.json --md-out /app/work/topic_report.md
```
- Optional `--input-dir` / `--case-json`; falls back across `[explicit, /input, /app/input, ./input, ./materials, .]`.
- Deduplicates prior works (`PW-*-DUP`), extracts 5-tuple & operational prerequisites from `case.json` or markdown/prose, and builds `acronym_isolation[]`.

## Step 2 — Score Novelty-vs-Feasibility-vs-Impact & Package Contract (<1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/score_topic_rubric.py \
  --audit-json /app/work/topic_audit.json --out /app/work/topic_rubric.json \
  --build-result --out-dir /app/output
```
- Computes `prior_work_matrix`, `competitor_overlap_analysis`, `novelty_inflation_guard`, 4-axis `novelty_decomposition`, `conflicting_evidence` (contradictions + negative counter-evidence), `risk_feasibility_tradeoff_matrix`, and `rubric_scores`.
- **Symmetric Status**: `status="success", uncertainties=[]` when all 5 prerequisites are verified, no overclaim/missing baseline exists, and prior works are present; `status="partial"` only on genuine assumptions, blocked gates, overclaim, or missing gaps.

## Step 3 — Verify Thresholds, Counter-Evidence & Excerpts

Confirm `question_formulation.falsification_condition` preserves concrete numeric thresholds from input, `conflicting_evidence[]` retains contradictions and negative results, and `evidence[]` quotes verbatim excerpts.

## Step 4 — Non-Deadlocking Validation & Clean Termination

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_topic_output.py \
  --audit-json /app/work/topic_audit.json --out-dir /app/output --out /app/work/validation_report.json
```
- **Exit 0 (`critical_errors == []`)**: Advisory `warnings[]` do not block; fix genuine comparability/prerequisite gaps in at most one pass and terminate cleanly without retrying cosmetic warnings.
- **Exit 1**: Only on missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` key/file, or `TODO`/`TBD` placeholders.

## Reference Schema & Contracts

| Output Section | Required Content |
| --- | --- |
| `question_formulation` | 5-tuple + `baseline_fallback_rule` grounded in local proposal |
| `novelty_decomposition` | `problem`, `method`, `data`, `scale` overlap vs genuine gap |
| `novelty_inflation_guard` | `overclaim_guard_triggered`, `max_competitor_similarity`, `matched_prior_work_ids` |
| `feasibility_audit` | 5 prerequisites (`verified_in_input` / `explicit_assumption` / `missing_or_blocked`) + `failure_risks` |
| `conflicting_evidence` | Cross-work contradictions, negative counter-evidence (`Prior-B`), comparability caveats |

References: [novelty-feasibility-taxonomy.json](references/novelty-feasibility-taxonomy.json), [topic-evaluation-playbook.md](references/topic-evaluation-playbook.md), [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json).
