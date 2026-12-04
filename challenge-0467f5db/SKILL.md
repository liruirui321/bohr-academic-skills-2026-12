---
name: search-coverage-omission-analyzer
version: 1.0.0
description: >-
  Source-bound scientific search coverage and omission analysis skill (challenge-0467f5db).
  Freezes an auditable known-reference denominator, aligns Crossref/EuropePMC/publisher/local
  search rounds by DOI/PMID/PMCID/arXiv and normalized title-author-year keys, computes exact
  coverage and round-by-round marginal gain, classifies every omitted item with query/field/
  time-window/source evidence, detects empty synonym-spinning ("补检空转"), and separates
  organizer-local incremental import states from query gains without fabricating live remote
  coverage or missing citations.
---

# Search Coverage & Omission Analyzer (`challenge-0467f5db`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied source documents, Crossref/EuropePMC/publisher payloads, reference graphs, query logs, and incremental import state files). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate remote live coverage or missing literature.

---

## Step 1 — Inspect Input Boundary, Sources & Contract

Run the zero-dependency coverage analyzer first to inventory `/input`:
```bash
python3 -B /skills/weekly-skill/scripts/analyze_coverage.py \
  --input-dir /input \
  --out /app/work/coverage_analysis.json \
  --md-out /app/work/coverage_report.md
```
Confirm from `/app/work/coverage_analysis.json`:
- `case_id`, `output_contract`, and the specific research scope, databases, fields, and time windows defined in `task.md` and `case.json`.
- Actual local files discovered (PDFs, Crossref/EuropePMC/publisher JSON/XML, retained reference graphs, query iteration logs, and any `incremental_import_state` manifests).
- **Never assume live network reachability** unless explicitly authorized and observed; clearly distinguish local frozen corpora/responses from live remote databases.

---

## Step 2 — Freeze & Deduplicate the Known-Reference Denominator

1. **Never define the denominator from search results ("以结果定义分母")**: construct `frozen_reference_set` strictly from supplied reference lists, review bibliographies, expert seed sets, or retained reference graphs.
2. Normalize identifiers (`doi`, `pmid`, `pmcid`, `arxiv_id`) and compute a fallback fingerprint `(norm_title, first_author_surname, year)`.
3. Flag and preserve—never silently drop—anomalous items:
   - `retracted` or `withdrawn`
   - `unavailable_fulltext` / `paywalled`
   - `identifier_conflict` (e.g., DOI points to different title/year than citation record)
   - `duplicate_in_reference_set` (deduplicate into `eligible_reference_count` while logging `raw_reference_count` and merge reason)
   - `missing_metadata`
4. Keep every omitted item in the denominator (or explicitly separated in `ineligible_excluded` with documented exclusion rationale). Never mark an unfound item as "irrelevant" just because queries missed it.

---

## Step 3 — Align Search Rounds, Measure Coverage & Detect Empty Spin

1. Align each search round (`query_rounds[]`) and any `incremental_import_states[]` against `frozen_reference_set` using explicit match tiers (`exact_doi`, `exact_pmid`, `exact_pmcid`, `exact_arxiv`, `title_author_year_match`, `unmatched`).
2. Compute deterministic counts:
   - `covered_count + omitted_count == eligible_reference_count`
   - `coverage_rate = covered_count / eligible_reference_count`
   - `omission_rate = omitted_count / eligible_reference_count`
3. Track per-round marginal gain (`new_unique_hits`, `duplicate_hits_already_covered`, `cumulative_coverage_rate`):
   - If a supplementary query round yields `new_unique_hits == 0` (`is_empty_spin: true`), **flag it honestly as zero marginal gain**—never claim omission decreased ("补检空转").
   - Separate hits gained via `incremental_import_state` (organizer-local corpus ingestion) from hits gained via query reformulation.

---

## Step 4 — Classify Every Omission & Design Targeted Recovery

For every missed reference item (`omitted_items[]`), assign a root-cause category from [miss-taxonomy.json](references/miss-taxonomy.json) (`query_synonym_miss`, `field_restriction_too_narrow`, `time_window_truncation`, `source_db_not_indexed`, `identifier_anomaly_or_conflict`, `retracted_or_unavailable`, `screening_false_exclusion`, `incremental_import_pending`, `other`) and bind it to:
- Specific `query_id`, `search_field` (e.g., `title_only` vs `title_abstract_keywords`), `time_window`, and `source_db` that failed to retrieve it.
- Concrete, non-vague `root_cause_evidence` copied from the actual query parameters and reference metadata.
- Actionable `targeted_supplemental_query` (or explicit `stopping_criterion_met` / `manual_review_target` when residual omissions cannot be resolved within local authorized sources).

Assemble `/app/output/result.json` with `case_id`, `output_contract` fields, `result`, `evidence[]` (verbatim excerpts grounded in input sources), `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_coverage_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/coverage_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (denominator mismatch, missing omitted-item attribution, false omission reduction on zero-hit spin, ungrounded `verbatim_excerpt`, fabricated live remote coverage claim, or placeholder text) until exit code `0`.

For matching rules, miss taxonomy details, and stopping rules, read [coverage-omission-playbook.md](references/coverage-omission-playbook.md).
