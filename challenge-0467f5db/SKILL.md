---
name: search-coverage-omission-analyzer
version: 2.1.0
description: >-
  Source-bound scientific search recall and omission audit skill (challenge-0467f5db).
  Auto-discovers inputs cleanly, freezes known-reference and anchor/seed denominators
  with homonym and differing-DOI safety, builds PICO/concept gap and per-DB marginal
  recall matrices, quantifies 1-hop backward/forward citation snowballing, classifies
  missed records (`query_term_gap`, `boolean_exclusion`, `db_index_gap`, `date_cutoff`),
  proposes precision-guarded refined queries, and validates symmetric outputs.
---

# Search Coverage & Omission Analyzer (`challenge-0467f5db`)

Audit local source materials (`case.json`, `task.md`, Crossref/EuropePMC/publisher payloads, `.bib`/`.ris`/`.csv`/`.pdf`, citation graphs, query rounds, `incremental_import_states`). Write working artifacts under `/app/work` and final `result.json` under `/app/output`. Never derive denominators from retrieved hits, drop missed references, claim omission dropped on zero-hit spin, or fabricate remote coverage.

---

## Step 1 — Auto-Discovery & Deterministic Pre-Flight (`< 2s`)

Both scripts resolve inputs via `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping implicit directories with no non-hidden files (so empty `./input/.DS_Store` falls back cleanly to `./materials/`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_coverage.py \
  --out /app/work/coverage_analysis.json \
  --md-out /app/work/coverage_report.md \
  --emit-result /app/output/result.json
```
Inspect `/app/work/coverage_analysis.json`:
- Verify `case_id`, `output_contract`, `local_boundary` (`live_remote_coverage: "not_checked_offline"`), and `pdf_previews` (`needs_ocr`).
- Confirm `reference_set_summary` (`raw_reference_count`, `eligible_reference_count`, `duplicate_count`, `retracted_or_unavailable_count`, `anchor_seed_count`).

---

## Step 2 — Denominator Safety, PICO Gaps & Per-DB Marginal Recall

1. **Frozen Denominator & Anchor Recall (`anchor_seed_recall`)**:
   - Enforce `covered_count + omitted_count == eligible_reference_count` (`exact_doi`, `exact_pmid`/`pmcid`/`arxiv`, `title_author_year_match`).
   - Protect against homonyms (`Wang, Li` vs `Wang, Lei`) and differing DOIs during deduplication and matching; flag identifier conflicts (`sim < 0.55`) and retracted/unavailable records in `uncertainties[]`.
2. **PICO Matrix & Order-Independent DB Contribution (`database_contribution_matrix`)**:
   - Quantify `pico_concept_coverage_matrix` (`facet_recall_rate`, `missing_terms_in_queries`, `has_query_gap`).
   - Report per-DB `db_recall_rate`, `unique_covered_count`, `leave_one_out_recall_drop`, and `precision_proxy`. Separate `incremental_import` from query gains; mark any `supplemental_query` with `new_unique_hits == 0` as `is_empty_spin: true` (`reported_omission_decreased: false`).

---

## Step 3 — Citation-Snowballing & Missed-Record Root-Cause Taxonomy

1. **1-Hop Snowballing (`snowballing_analysis`)**:
   - Quantify `backward_snowball_recoverable_count`, `forward_snowball_recoverable_count`, `combined_keyword_plus_snowball_recall`, `keyword_blindspot_rescue_rate`, and `unreached_by_keyword_and_snowball_ids`.
2. **Root-Cause Taxonomy (`omitted_items[]`, `leakage_attribution`, `root_cause_taxonomy`)**:
   - Classify each omitted reference with [miss-taxonomy.json](references/miss-taxonomy.json) (`miss_category`, `leakage_axis`) and `root_cause_code` (`query_term_gap`, `boolean_exclusion`, `db_index_gap`, `date_cutoff`, `identifier_or_access_gap`), bound to `attributed_query_id`, `attributed_field`, `attributed_source`, and verbatim `root_cause_evidence`.
3. **Precision-Guarded Queries (`refined_query_proposals`)**:
   - Keep core PICO `AND`-intersection intact and restrict new synonyms to `[Title/Abstract]` with `precision_guard_strategy`.

---

## Step 4 — Symmetric Contract & Non-Deadlocking Validation

- Emit 100% symmetric top-level keys (`case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`). Never copy `output_contract` path spec keys (`result.json`, `result_json`, `type: "path"`) into `result.json` or write unrequested sidecar files to `/app/output`.
- Clean solvable cases MUST emit `status: "success"` and `uncertainties: []`; trap/anomaly cases emit `status: "partial"` with concrete `uncertainties[]` and verbatim `evidence[]`.
- Validate once (auto-discovers case, analysis, and output paths):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_coverage_output.py \
  --analysis-json /app/work/coverage_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit `1`**: Hard contract/integrity failure — fix and re-run. **Exit `0`**: Valid (`warnings[]` are advisory).
- Reference: [coverage-omission-playbook.md](references/coverage-omission-playbook.md) and [output-schema.json](references/output-schema.json).
