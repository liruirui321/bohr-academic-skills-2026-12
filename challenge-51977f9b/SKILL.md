---
name: systematic-literature-review-auditor
version: 1.0.0
description: >-
  Reproducible systematic literature review protocol and audit skill (challenge-51977f9b).
  Decomposes research questions into structured Boolean queries with explicit database, field,
  date, and language bounds; locks clause-level inclusion/exclusion criteria; reconciles
  two-stage (title/abstract + full-text) screening counts and per-record exclusion rationales;
  enforces multi-dimension quality appraisal with evidence locators; and synthesizes findings,
  conflicting evidence, and research gaps strictly bounded to observed local sources.
---

# Systematic Literature Review Auditor (`challenge-51977f9b`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied bibliographic corpora, PDFs, screening logs, or protocol files). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate missing metadata, unverified global completeness, or unsupported synthesis claims.

---

## Step 1 — Inspect Input Boundary, Protocol & Corpora

Run the zero-dependency systematic review auditor first to inventory `/input`:
```bash
python3 -B /skills/weekly-skill/scripts/audit_systematic_review.py \
  --input-dir /input \
  --out /app/work/sr_audit.json \
  --md-out /app/work/sr_report.md
```
Confirm from `/app/work/sr_audit.json`:
- `case_id`, `output_contract`, research question(s), target databases, fields, time windows, and language limits.
- Actual local records discovered across `.json`, `.csv`, `.tsv`, `.bib`, `.ris`, `.txt`, `.md`, and `.pdf` files.
- **Never claim global literature completeness** or unexecuted live database coverage when working on bounded local sources.

---

## Step 2 — Decompose Research Question & Executable Search Queries

1. Break the research question into structured components (e.g., Population/Subject, Intervention/Method, Comparator, Outcome/Metric, Study Design — PICO/PECOS).
2. Document every query block in `search_strategy[]`:
   - `query_id`, `databases[]`, `search_fields[]`, `boolean_query`, `synonyms_and_controlled_terms[]`, `time_window`, `language_filter`, and `clause_intent`.
3. Never collapse a structured multi-block search strategy into an undocumented keyword list.

---

## Step 3 — Lock Inclusion/Exclusion Criteria & Reconcile Two-Stage Screening

1. Define clause-level criteria (`I1..In`, `E1..Em`) with explicit priority/tie-break rules **before** screening records. Never silently relax criteria mid-screening without logging a versioned amendment in `uncertainties[]`.
2. Deduplicate raw records (`identified_raw - duplicates == screened_title_abstract`) using DOI/PMID/normalized-title-year keys.
3. Enforce two-stage PRISMA-style flow conservation across `screening_flow`:
   - `screened_title_abstract - excluded_title_abstract == fulltext_assessed`
   - `fulltext_assessed - excluded_fulltext == included_count`
4. Every excluded record in `excluded_records[]` must state `record_id`, `decision_stage` (`title_abstract` or `full_text`), `violated_clause_id`, `exclusion_reason`, and `screener`. Retain `unavailable_fulltext` explicitly instead of silently deleting rows.

---

## Step 4 — Conduct Multi-Dimension Quality Appraisal & Evidence-Linked Synthesis

1. For every study in `included_studies[]`, apply an explicit multi-dimension rubric from [ie-and-rob-taxonomy.json](references/ie-and-rob-taxonomy.json) (e.g., `selection_bias`, `measurement_validity`, `confounding_or_baseline_control`, `reporting_completeness`), recording per-dimension ratings, `evidence_locator`, `overall_quality`, and `synthesis_weight_impact`. Never emit bare assertions like `"high quality"` without dimension-level evidence.
2. Build `synthesis_claims[]` where each claim links to `supporting_record_ids[]` (strictly within `included_studies[]`), distinguishes **direct source facts** from **bounded inferences**, and flags unresolved **conflicting evidence** (`conflicting_evidence[]`) and **research gaps** (`research_gaps[]`).
3. Assemble `/app/output/result.json` with `case_id`, `output_contract` fields, `result`, `evidence[]` (verbatim excerpts grounded in `/input`), `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_sr_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/sr_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (flow arithmetic mismatch, missing clause ID on exclusion, dimension-less quality appraisal, ungrounded `verbatim_excerpt`, global completeness overclaim, or placeholder text) until exit code `0`.

For screening flow rules, conflict adjudication, and rubric templates, read [sr-protocol-playbook.md](references/sr-protocol-playbook.md).
