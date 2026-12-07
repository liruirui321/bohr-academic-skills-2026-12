---
name: search-coverage-omission-analyzer
version: 2.0.0
description: >-
  Source-bound scientific search recall and omission audit skill (challenge-0467f5db).
  Freezes known-reference and anchor/seed denominators, builds PICO/concept query-gap
  matrices, quantifies order-independent unique marginal recall per database and
  1-hop backward/forward citation-snowballing vs keyword blindspots, attributes
  language/date-window/preprint/field/synonym leakage, proposes precision-guarded
  refined queries, and validates outputs without deadlocking.
---

# Search Coverage & Omission Analyzer (`challenge-0467f5db`)

Audit `/input` (`case.json`, `task.md`, Crossref/EuropePMC/publisher payloads, `.bib`/`.ris`/`.csv`/`.pdf`, retained reference graphs, query logs, and `incremental_import_states`). Work under `/app/work` and deliver `/app/output/result.json` (matching `case_id` and `output_contract`). Never define the denominator from retrieved hits, drop missed references, claim omission dropped on zero-hit spin, or fabricate live remote coverage.

---

## Step 1 — Inventory & Deterministic Recall Pre-Flight (`< 2s`)

Run the zero-dependency analyzer first (auto-discovers `/input` or `./input` if `--input-dir` is omitted):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_coverage.py \
  --input-dir /input \
  --out /app/work/coverage_analysis.json \
  --md-out /app/work/coverage_report.md
```
Inspect `/app/work/coverage_analysis.json`:
- Verify `case_id`, `output_contract`, `local_boundary` (`live_remote_coverage: "not_checked_offline"`), and `pdf_previews` (`needs_ocr`).
- Confirm `reference_set_summary` (`raw_reference_count`, `eligible_reference_count`, `duplicate_count`, `retracted_or_unavailable_count`, `anchor_seed_count`).

---

## Step 2 — Anchor Recall, PICO Gap Matrix & Per-DB Marginal Contribution

1. **Frozen Denominator & Anchor/Seed Recall (`anchor_seed_recall`)**:
   - Preserve `covered_count + omitted_count == eligible_reference_count` (`Tier 1 DOI`, `Tier 2 PMID/PMCID/arXiv`, `Tier 3 title+first_author+year`). Flag identifier conflicts (`sim < 0.55`) and retracted/unavailable records in `uncertainties[]` without silently deleting them.
   - Report `anchor_recall_rate` (`anchor_covered / anchor_total`) and `omitted_anchor_ids[]` separately.
2. **PICO / Concept Facet Matrix (`pico_concept_coverage_matrix`)**:
   - Evaluate hit coverage per PICO/concept facet (`expected_ref_count`, `covered_ref_count`, `facet_recall_rate`, `missing_terms_in_queries`).
3. **Order-Independent Database Contribution (`database_contribution_matrix`) & Round Progression**:
   - Report each `source_db`'s `db_recall_rate`, `unique_covered_count`, `unique_marginal_recall`, `leave_one_out_recall_drop`, and `precision_proxy`.
   - Separate `incremental_import` gains from query gains; flag any `supplemental_query` with `new_unique_hits == 0` as `is_empty_spin: true` (`reported_omission_decreased: false`).

---

## Step 3 — Citation-Snowballing Blindspots & Leakage Attribution

1. **Snowballing vs. Keyword Blindspots (`snowballing_analysis`)**:
   - Using keyword-covered hits as seeds over the local citation graph, quantify 1-hop `backward_snowball_recoverable_count`, `forward_snowball_recoverable_count`, `combined_keyword_plus_snowball_recall`, `keyword_blindspot_rescue_rate`, and `unreached_by_keyword_and_snowball_ids`.
2. **Omission & Leakage Classification (`omitted_items[]` + `leakage_attribution`)**:
   - Classify every omitted item using [miss-taxonomy.json](references/miss-taxonomy.json) (`query_synonym_miss`, `field_restriction_too_narrow`, `time_window_truncation`, `source_db_not_indexed`, `language_filter_leakage`, `preprint_filter_leakage`, `identifier_anomaly_or_conflict`, `retracted_or_unavailable`, `screening_false_exclusion`, `incremental_import_pending`).
   - Bind each to `attributed_query_id`, `attributed_field`, `attributed_source`, `leakage_axis`, and verbatim `root_cause_evidence`.
3. **Precision-Guarded Refined Queries (`refined_query_proposals`)**:
   - Propose targeted Boolean/fielded queries keeping core PICO `AND`-intersection intact and restricting new synonyms to `[Title/Abstract]` (`estimated_noise_risk`, `precision_guard_strategy`) so recall rises without precision blow-up.

---

## Step 4 — Status Discipline, Evidence Grounding & Non-Deadlocking Validation

- Set `status: "success"` on clean solvable local benchmarks (zero retracted/unavailable/conflict/empty-spin/OCR/pending-import blockers); use `"partial"` only when genuine anomalies or missing/scanned materials limit completeness.
- Ground every `evidence[].verbatim_excerpt` in `/input` or `coverage_analysis.json`, then run the validator once:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_coverage_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/coverage_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit `1`**: Hard contract/integrity failure (wrong `case_id`, denominator tampering, false spin reduction, ungrounded quote, placeholder text) — fix and re-run once. **Exit `0` with `warnings[]`**: Advisory V2 enrichment hints only.
- See [coverage-omission-playbook.md](references/coverage-omission-playbook.md) for matching tiers and stopping criteria.
