---
name: multi-database-federated-search
version: 1.3.0
description: >-
  Source-bound multi-database federated literature search, native syntax translation
  (PubMed MeSH, Scopus TITLE-ABS-KEY, WoS TS=, IEEE Xplore, CNKI, OpenAlex, arXiv),
  PRISMA hit/dedup reconciliation, homonym-guarded deduplication, preprint/erratum
  linkage, and coverage/date/language bias audit (challenge-5c918ff0). Resiliently
  discovers [explicit, /input, /app/input, ./input, ./materials, .] without failing
  on missing /input, and honors symmetric result.json contracts.
---

# Multi-Database Federated Search & Merge Provenance (`challenge-5c918ff0`)

Follow this 5-step protocol for `case.json`, `task.md`, and supplied Crossref/EuropePMC/OpenAlex/PubMed/arXiv/Scopus/WoS/IEEE/CNKI payloads, XMLs, RIS/BibTeX, CSV/TSVs, reference graphs, incremental imports, and PDFs. Write deliverables to `/app/output/result.json` without fabricating live remote coverage.

---

## Step 1 — Inventory Sources, Native Query Translation & Import States

Run the zero-dependency multi-database normalizer and merger first (accepts optional `--input-dir` / `--case-json`, falling back across `[explicit, /input, /app/input, ./input, ./materials, .]`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/merge_multidb.py \
  --out /app/work/multidb_merge.json --md-out /app/work/multidb_report.md --emit-result --out-dir /app/output
```
Inspect `/app/work/multidb_merge.json`:
- Verify `query_translation_matrix[]`: PubMed `[tiab]/[mh]/[dp]`, Scopus `TITLE-ABS-KEY`, WoS `TS=(...) PY=`, IEEE `"Document Title"/"Abstract"`, CNKI `TI=/AB=/YE=`, OpenAlex `title_and_abstract.search`, arXiv `ti:/abs:/submittedDate`, Crossref `query.bibliographic`.
- Isolate `is_incremental_import: true` entries from federated query counts and flag `query_drift` or `missing_requested_database` in `uncertainties[]`.

---

## Step 2 — Normalize Heterogeneous Fields, Preprints & Errata

Map every record per [field-mapping-rules.json](references/field-mapping-rules.json):
- Standardize `doi`, `pmid`, `pmcid`, `arxiv_id` (strip `vN` for dedup), `authors[]`, `journal`, `year`, `publication_type`, `publication_stage`, and `abstract` (reconstruct OpenAlex inverted indices).
- Separate **`missing_in_source`** from **`unknown_unparsed`** (never coerce to `0`).
- Preserve `retracted_flag: true` (`RetractionIn` vs `RetractionOf`), flag `correction_or_erratum_flag: true`, and build `preprint_published_linkage[]` and `erratum_correction_links[]`.

---

## Step 3 — Transitive & Homonym-Guarded Deduplication

1. Tier 1 (`doi`, `pmid`, `pmcid`, `arxiv_id` gated by `title_sim >= 0.55` to block ID collisions) with transitive ID propagation.
2. Tier 2 (CJK-aware `norm_title` Jaccard `>= 0.86` + homonym-guarded `authors_compatible` surname & initial check + `|y1 - y2| <= 1`; never fuzzy-merge errata into targets).
3. Enforce PRISMA conservation in `merge_summary.prisma_reconciliation`: `sum(db_hits) - duplicates_merged_count == merged_unique_records`.

---

## Step 4 — Coverage, Date & Language Bias Audit + Symmetric Status

1. Emit `source_coverage_summary[]` and `database_bias_and_dedup_audit` (`dedup_tier_breakdown`, `single_db_blind_spot_ratio`, `preprint_share_ratio`, `language_bias`, `date_coverage`, `coverage_bias`, `systematic_missing_fields_by_db`).
2. Declare offline boundaries (`live_remote_coverage: "not_checked_offline"`, `global_novelty_claim: false`).
3. Set `status="success", uncertainties=[]` on clean solvable cases; `status="partial"` when degradation, ID collision, missing requested DB, substantive field conflict, or query drift exists. Write `/app/output/result.json` per [output-schema.json](references/output-schema.json).

---

## Step 5 — Deterministic 10-Point Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_multidb_output.py \
  --merge-json /app/work/multidb_merge.json --out-dir /app/output --out /app/work/validation_report.json
```
Resolve any non-zero exit (count imbalance, dedup tier mismatch, missing `field_provenance`, dropped conflict, ungrounded excerpt, false live/novelty claim, or placeholder text) until exit `0`.

## Reference Files
- [field-mapping-rules.json](references/field-mapping-rules.json), [multidb-playbook.md](references/multidb-playbook.md), [config-schema.json](references/config-schema.json), [output-schema.json](references/output-schema.json).
