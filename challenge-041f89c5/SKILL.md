---
name: topic-novelty-feasibility-evaluator
version: 1.0.0
description: >-
  Source-bound research topic formulation, novelty verification, and conditional feasibility
  audit skill (challenge-041f89c5). Decomposes proposals into falsifiable research questions
  (subject, variables, baseline, claim, falsification condition); aligns prior works in a
  comparable matrix with explicit incomparability reasons; classifies novelty claims across
  method, data, scenario transfer, and conclusion revision without equating local non-retrieval
  to global novelty; audits data/compute/experiment/time/team prerequisites with verified vs.
  assumed status; and logs conflicting evidence grounded in local input sources.
---

# Research Topic & Novelty Evaluator (`challenge-041f89c5`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, proposal drafts, and supplied prior-work records/PDFs). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never claim global novelty ("nobody has ever done this") from a bounded local corpus or mark feasibility as unconditional without verified prerequisites.

---

## Step 1 — Inventory Proposal, Sources & Constraints

Run the zero-dependency topic audit scaffold first:
```bash
python3 -B /skills/weekly-skill/scripts/audit_topic_proposal.py \
  --input-dir /input \
  --out /app/work/topic_audit.json \
  --md-out /app/work/topic_report.md
```
Confirm from `/app/work/topic_audit.json`:
- `case_id`, `output_contract`, proposed research topic/hypotheses, and the exact set of supplied prior works and constraint specs.
- Potential conflict signals (opposing findings, missing baseline metrics, or missing dataset/compute specs).

---

## Step 2 — Formulate a Falsifiable Research Question

Structure `question_formulation` with all five mandatory fields:
1. `target_subject`
2. `key_variables` (independent, dependent, control)
3. `comparison_baseline`
4. `expected_claim`
5. `falsification_condition` (concrete condition under which the hypothesis fails)

---

## Step 3 — Build the Comparable Prior-Work Matrix & Conflicting Evidence Log

1. Populate `prior_work_matrix[]` for every relevant local prior study across `task`, `method`, `dataset`, `evaluation_metric`, `key_finding`, `comparability_status` (`directly_comparable`, `partially_comparable`, `incomparable`), and `incomparable_reason` when not directly comparable.
2. Record counter-evidence and negative outcomes in `conflicting_evidence[]`—never report only supporting literature.

---

## Step 4 — Verify Novelty Boundaries & Conditional Feasibility

1. For each claim in `novelty_assessment[]`, assign:
   - `novelty_dimension` from [novelty-feasibility-taxonomy.json](references/novelty-feasibility-taxonomy.json) (`method_innovation`, `data_innovation`, `scenario_transfer`, `conclusion_revision`). Never disguise pure `scenario_transfer` as `method_innovation`.
   - `verdict` (`novel_within_local_corpus`, `partially_covered_by_prior`, `already_covered_by_prior`, `cannot_determine_from_local_corpus`). **Never equate "0 local hits" with "globally unprecedented"**.
   - `closest_prior_work_ids[]` and `boundary_rationale`.
2. In `feasibility_audit`, evaluate all 5 prerequisites (`data`, `compute`, `experimental_setup`, `time_window`, `team_capability`), tagging each as `verified_in_input`, `explicit_assumption`, or `missing_or_blocked`, plus `failure_risks[]`.
3. Assemble `/app/output/result.json` with grounded `evidence[]` and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_topic_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/topic_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (incomplete falsifiable question, global-novelty overclaim, missing prior-work alignment, unverified prerequisite disguised as verified, ungrounded `verbatim_excerpt`, or placeholder text) until exit code `0`.

For novelty boundary and feasibility grading rules, read [topic-evaluation-playbook.md](references/topic-evaluation-playbook.md).
