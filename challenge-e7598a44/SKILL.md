---
name: question-driven-iterative-search
version: 2.0.0
description: >-
  Source-bound research-question-driven literature search, PICO/PECO facet decomposition,
  zero-facet-drop Boolean query mapping, and convergence auditing skill (challenge-e7598a44).
  Decomposes complex questions into PICO/PECO and 6-facet subquestions, maps every facet
  to OR-expanded/AND-joined Boolean clauses, diagnoses round recall/precision trade-offs,
  builds a record-level question-facet coverage matrix with missing_facets, grounds verbatim
  excerpts, and validates outputs without deadlocking or fabricating live recall.
---

# Research-Question-Driven Iterative Search (`challenge-e7598a44`)

Audit `/input` (`case.json`, `task.md`, `.json`/`.jsonl`/`.csv`/`.tsv`/`.ris`/`.bib`/`.pdf`, query rounds, and labelled synthetic conflict/duplicate fixtures). Work under `/app/work`, deliver `/app/output/result.json` (matching `case_id` and `output_contract`) with zero unrequested sidecars, and never fabricate live database recall, unseen papers, or human sign-off.

---

## Step 1 — Inventory Scope, Question & Local Fixtures (`< 2s`)

Run the zero-dependency planner and auditor first:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/plan_and_audit_search.py \
  --input-dir /input \
  --out /app/work/question_search_audit.json \
  --md-out /app/work/question_search_report.md
```
Inspect `/app/work/question_search_audit.json`:
- Verify `case_id`, `output_contract`, `pdf_previews` (`needs_ocr`), and `boundary_declaration` (`live_database_recall: "not_checked_offline"`, `human_review_fabricated: false`).
- Quarantine `is_synthetic_fixture: true` records strictly as **input fixtures to audit**, never as expected answers.

---

## Step 2 — Decompose into PICO/PECO Facets & Zero-Drop Boolean Clauses

1. Decompose the research question into `pico_decomposition[]` (`population`, `intervention_or_method`, `comparator`, `outcome`, `constraints`) and 6-facet `subquestions[]` (`object`, `mechanism`, `method`, `time_window`, `comparison`, `evidence_requirement`).
2. Map **every** required facet explicitly to a Boolean clause (`OR` controlled MeSH/domain synonyms within each facet, `AND` across facets — zero dropped facets!) in `query_plan[]` (`execution_mode`: `prerequisite` or `parallel`).

---

## Step 3 — Audit Multi-Round Trade-offs & Question-Facet Coverage Matrix

1. Track `iteration_rounds[]`, `round_diagnostics[]`, and `query_refinements[]`:
   - Flag `overly_narrow_zero_hit` (broaden via `OR` synonyms without dropping `AND` facets), `noisy_low_precision` (restore dropped `AND` facets + `[Title/Abstract]` guard), and `diminishing_return_spin` (`new_evidence_hits == 0`, `is_diminishing_return: true`).
2. Inspect `question_facet_coverage_matrix[]` and `record_facet_matrix[]`:
   - Explicitly separate records satisfying **all** required facets (`satisfies_all_required_facets: true`) from partial hits (`missing_facets[]`) and off-topic noise.
3. Align `subquestion_evidence_matrix[]` (`supported`, `conflicting_evidence`, `partial_gap`, `unsupported_in_snapshot`) with verbatim grounded `evidence[]` + locators.

---

## Step 4 — Stopping Gate, Status Discipline & Non-Deadlocking Validation

1. Set `stopping_decision.stop_reason` from [convergence-rules.json](references/convergence-rules.json) (`evidence_sufficient`, `marginal_gain_exhausted`, `manual_review_required`, `snapshot_boundary_reached`).
2. Set `status: "success"` on clean solvable local benchmarks (zero gaps/conflicts/spin/OCR/identifier-conflict/synthetic-fixture blockers); use `"partial"` when genuine gaps, conflicts, spin, or missing/scanned materials limit completeness, and write `/app/output/result.json` matching [output-schema.json](references/output-schema.json).
3. Run the deterministic validator before delivery:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_question_search.py \
  --case-json /input/case.json \
  --audit-json /app/work/question_search_audit.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```
- **Exit `1`**: Fatal contract/integrity/grounding error — fix and re-run once. **Exit `0` with `warnings[]`**: Advisory hints only.
- See [question-search-playbook.md](references/question-search-playbook.md) for decomposition and stopping rules.
