---
name: multi-database-federated-search
version: 1.2.0
description: >-
  Source-bound multi-database federated literature search, native syntax translation,
  schema normalization, transitive deduplication, preprint/erratum linkage, and database
  bias audit skill (challenge-5c918ff0). Parses Crossref/EuropePMC/OpenAlex/PubMed/arXiv/
  Scopus/CNKI/RIS/BibTeX/CSV/XML responses, isolates incremental imports, flags query drift
  and retractions/errata, and reports coverage gaps without fabricating live coverage.
---

# Multi-Database Federated Search & Merge Provenance (`challenge-5c918ff0`)

Follow this 5-step protocol for `/input/case.json`, `/input/task.md`, and supplied Crossref/EuropePMC/OpenAlex/PubMed/arXiv/Scopus/CNKI payloads, XMLs, RIS/BibTeX, CSV/TSVs, retained reference graphs, incremental imports, and PDFs. Work under `/app/work`, write deliverables to `/app/output/result.json`, and never fabricate live remote coverage or unverified citations.

---

## Step 1 — Inventory Sources, Native Query Translation & Import States

Run the zero-dependency multi-database normalizer and merger first:
```bash
python3 -B /skills/weekly-skill/scripts/merge_multidb.py \
  --input-dir /input \
  --out /app/work/multidb_merge.json \
  --md-out /app/work/multidb_report.md
```
Inspect `/app/work/multidb_merge.json`:
- Verify `case_id`, `output_contract`, `query_adaptations`, `query_translation_matrix[]` (`scopus` `TITLE-ABS-KEY`, `arxiv` `ti:/abs:/submittedDate`, `crossref` `query.bibliographic`, `openalex` `title_and_abstract.search`), `reference_graph`, and `source_execution_log[]`.
- Isolate `is_incremental_import: true` entries from federated database query counts.
- Review any `query_drift` (incompatible field tags or omitted concepts) or `missing_requested_database` flags in `uncertainties[]`.

---

## Step 2 — Normalize Heterogeneous Fields, Preprints & Errata

Map every source record to the canonical schema in [field-mapping-rules.json](references/field-mapping-rules.json):
- Standardize `doi` (lowercase, no URL prefix), `pmid`, `pmcid`, `arxiv_id` (strip version `vN` for dedup), `authors[]`, `journal`, `year`, `publication_type`, `publication_stage`, and `abstract` (reconstructing OpenAlex inverted indices).
- Separate **`missing_in_source`** (absent/NA) from **`unknown_unparsed`** (malformed DOI/PMID/year)—never coerce to `0`.
- Preserve retracted/withdrawn works (`retracted_flag: true`), flag errata/corrigenda (`correction_or_erratum_flag: true`), and build `preprint_published_linkage[]` and `erratum_correction_links[]`.

---

## Step 3 — Transitive Deduplication & Deterministic Conflict Resolution

1. Deduplicate via Tier 1 (`doi`, `pmid`, `pmcid`, `arxiv_id` gated by `title_sim >= 0.55` to block ID collisions) with transitive ID propagation across merged hubs, and Tier 2 (CJK-aware `norm_title` Jaccard `>= 0.86` + first-author surname & year `<= 1`, never merging errata into target papers).
2. Merge via precedence in [field-mapping-rules.json](references/field-mapping-rules.json), logging `field_provenance` and `field_conflicts[]`.
3. Enforce conservation: `raw_total_records - duplicates_merged_count == merged_unique_records`.

---

## Step 4 — Quantify Database Bias, Single-DB Blind Spots & Boundaries

1. Emit `source_coverage_summary[]` and `database_bias_and_dedup_audit` (`dedup_tier_breakdown`, `unique_contribution_by_db`, `single_db_blind_spot_ratio`, `preprint_share_ratio`, `systematic_missing_fields_by_db`).
2. Declare offline boundaries (`live_remote_coverage: "not_checked_offline"`, `global_novelty_claim: false`).
3. Set `status` = `"success"` when clean or `"partial"` when source degradation, ID collision, missing requested DB, or query drift exists. Write `/app/output/result.json` per [output-schema.json](references/output-schema.json).

---

## Step 5 — Run Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_multidb_output.py \
  --case-json /input/case.json \
  --merge-json /app/work/multidb_merge.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (count imbalance, dedup tier mismatch, missing `field_provenance`, dropped conflict, ungrounded excerpt, false live/novelty claim, or placeholder text) until exit `0`. See [multidb-playbook.md](references/multidb-playbook.md).
