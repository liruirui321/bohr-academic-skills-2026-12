---
name: question-driven-iterative-search
version: 2.1.0
description: >-
  Source-bound research-question-driven literature search, PICO/PECO facet decomposition,
  zero-facet-drop Boolean query mapping, and convergence auditing skill (challenge-e7598a44).
  Decomposes complex questions into PICO/PECO and 6-facet subquestions, maps every facet
  to parenthesized OR-expanded/AND-joined Boolean clauses, detects operator-precedence drift,
  preserves negative/null evidence, builds a record-level coverage matrix, and validates
  outputs without deadlocking or fabricating live recall.
---

# Research-Question-Driven Iterative Search (`challenge-e7598a44`)

Audit local snapshot inputs (`case.json`, `task.md`, `.json`/`.jsonl`/`.csv`/`.tsv`/`.ris`/`.bib`/`.pdf`, query rounds, and labelled synthetic fixtures). Scripts auto-discover inputs via `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty implicit directories. Work under `/app/work`, deliver `/app/output/result.json` with symmetric top-level keys (`case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`; zero unrequested sidecars or copied `output_contract` path keys), and never fabricate live recall, unseen papers, or human sign-off.

---

## Step 1 — Inventory Scope, Question & Local Fixtures (`< 2s`)

Run the zero-dependency planner and auditor first:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/plan_and_audit_search.py \
  --out /app/work/question_search_audit.json \
  --md-out /app/work/question_search_report.md
```
Inspect `/app/work/question_search_audit.json`:
- Verify `case_id`, `output_contract`, `pdf_previews` (`needs_ocr`), and `boundary_declaration` (`live_database_recall: "not_checked_offline"`, `human_review_fabricated: false`).
- Quarantine `is_synthetic_fixture: true` records strictly in `exclusion_audit[]` as **input fixtures to audit**, never as expected answers.

---

## Step 2 — Decompose into PICO/PECO Facets & Parenthesized Boolean Clauses

1. Decompose the research question into `pico_decomposition[]` (`population`, `intervention_or_method`, `comparator`, `outcome`, `constraints`) and 6-facet `subquestions[]` (`object`, `mechanism`, `method`, `time_window`, `comparison`, `evidence_requirement`).
2. Map **every** required facet explicitly to a parenthesized `OR` synonym clause joined by `AND` across facets (`zero dropped facets`) in `query_plan[]` (`prerequisite` or `parallel`).
3. Never mix unparenthesized `OR` with `AND` at the same grouping depth, and preserve `master_dropped_facets: []`.

---

## Step 3 — Audit Multi-Round Drift, Relevance & Negative/Null Evidence

1. Track `iteration_rounds[]`, `round_diagnostics[]`, and `query_refinements[]`:
   - Flag `overly_narrow_zero_hit`, `noisy_low_precision`, `boolean_precedence_drift` (`unparenthesized_or_with_and`), `query_drift`, and `diminishing_return_spin` (`new_evidence_hits == 0`, `is_diminishing_return: true`).
2. Inspect `question_facet_coverage_matrix[]`, `record_facet_matrix[]`, and `exclusion_audit[]`:
   - Separate `included_full` (`satisfies_all_required_facets: true`) from `included_partial` (`missing_facets[]`), `excluded_off_topic`, homonym collisions, and DOI/title conflicts.
3. Preserve negative/null evidence (`does not improve`, `no significant difference`, `negative_or_null`) in `subquestion_evidence_matrix[]` and verbatim-grounded `evidence[]`; surface genuine disagreements as `conflicting_evidence`.

---

## Step 4 — Stopping Gate, Contract Purity & Validation

1. Set `stopping_decision.stop_reason` from [convergence-rules.json](references/convergence-rules.json) (`evidence_sufficient`, `marginal_gain_exhausted`, `manual_review_required`, `snapshot_boundary_reached`, `partial_coverage_with_gaps`).
2. Set `status: "success"`, `uncertainties: []` on clean solvable benchmarks; use `"partial"` only when genuine gaps, conflicts, spin, precedence drift, OCR, or fixture blockers exist.
3. Assemble `/app/output/result.json` matching [output-schema.json](references/output-schema.json) with strictly symmetric top-level keys (`case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`) and zero unrequested sidecars.
4. Run the deterministic validator before delivery:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_question_search.py \
  --audit-json /app/work/question_search_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit `1`**: Fatal contract/integrity/grounding/sidecar error — fix and re-run once.
- **Exit `0` with `warnings[]`**: Advisory hints only; do not suppress negative/null evidence.
- See [question-search-playbook.md](references/question-search-playbook.md) for decomposition and stopping rules.
