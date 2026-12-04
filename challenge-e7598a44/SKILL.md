---
name: question-driven-iterative-search
version: 1.0.0
description: >-
  Source-bound research-question-driven literature search, subquestion decomposition,
  and convergence auditing skill (challenge-e7598a44). Decomposes complex scientific
  questions into structured facets (object, mechanism, method, time window, comparison,
  evidence requirement), plans dependency-aware multi-round queries with controlled term
  expansion, maps every subquestion to grounded paper evidence or explicit gaps, detects
  conflicting evidence and diminishing marginal returns, and enforces auditable stopping
  criteria without fabricating live database recall or human review.
---

# Research-Question-Driven Iterative Search (`challenge-e7598a44`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied attributed papers, query rounds, PDFs, or synthetic conflict/duplicate fixtures). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate live database recall, unseen papers, or human sign-off.

---

## Step 1 — Inventory Research Question, Scope & Input Fixtures

Run the zero-dependency question-driven search planner and auditor first:
```bash
python3 -B /skills/weekly-skill/scripts/plan_and_audit_search.py \
  --input-dir /input \
  --out /app/work/question_search_audit.json \
  --md-out /app/work/question_search_report.md
```
Confirm from `/app/work/question_search_audit.json`:
- `case_id`, `output_contract`, primary research question(s), constraints (time window, method, comparison), and supplied papers/query logs.
- Treat any synthetic duplicate exports or conflicting-opinion fixtures strictly as **input fixtures to audit**, never as expected answers.
- Finite-snapshot boundary: record `live_database_recall: "not_checked_offline"` and `human_review_fabricated: false`.

---

## Step 2 — Decompose into Structured Subquestions & Facets

Break the research question into atomic, searchable subquestions (`subquestions[]`):
- Each subquestion must specify `subquestion_id`, `question_text`, `facets` (`object`, `mechanism`, `method`, `time_window`, `comparison`, `evidence_requirement`), `priority`, and `depends_on[]` (prerequisite subquestions, if any).
- Never collapse a multi-part question into a single flat keyword string.

---

## Step 3 — Plan Queries, Expand Terms & Execute Multi-Round Alignment

1. Map each subquestion to planned queries in `query_plan[]` with `execution_mode` (`prerequisite` or `parallel`), controlled `term_expansions[]` (synonyms, abbreviations, cross-lingual variants, narrower/broader terms with drift guardrails).
2. Track every retrieval round in `iteration_rounds[]`:
   - `round_id`, `target_subquestion_ids[]`, `query_string`, `new_evidence_hits`, `duplicate_hits`, `is_diminishing_return` (`new_evidence_hits == 0`).
3. Map every subquestion in `subquestion_evidence_matrix[]` to verified papers (`supporting_paper_ids[]`), `coverage_status` (`supported`, `conflicting_evidence`, `partial_gap`, `unsupported_in_snapshot`), and verbatim excerpts.

---

## Step 4 — Evaluate Stopping Gate & Surface Conflicts / Gaps

1. Classify the overall convergence in `stopping_decision`:
   - `stop_reason` from [convergence-rules.json](references/convergence-rules.json) (`evidence_sufficient`, `marginal_gain_exhausted`, `manual_review_required`, `snapshot_boundary_reached`).
   - Any subquestion with `partial_gap`, `unsupported_in_snapshot`, or `conflicting_evidence` must appear in `uncertainties[]` with an actionable next query or `manual_review_target`.
2. Write `/app/output/result.json` matching [output-schema.json](references/output-schema.json).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_question_search.py \
  --case-json /input/case.json \
  --audit-json /app/work/question_search_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (missing subquestion facet decomposition, uncovered subquestion without gap explanation, unlogged diminishing-return spin, ungrounded `verbatim_excerpt`, false live/human-review claim, or placeholder text) until exit code `0`.

For decomposition, multi-round convergence, and conflict handling rules, read [question-search-playbook.md](references/question-search-playbook.md).
