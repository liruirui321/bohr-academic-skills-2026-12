---
name: multi-database-federated-search
version: 1.4.0
description: >-
  Source-bound multi-database federated literature search, native syntax translation
  (PubMed MeSH, Scopus TITLE-ABS-KEY, WoS TS=, IEEE Xplore, CNKI, Embase, arXiv),
  PRISMA flow accounting, homonym-guarded deduplication, preprint/erratum linkage,
  and coverage/date/language bias audit (challenge-5c918ff0). Resiliently discovers
  [explicit, /input, /app/input, ./input, ./materials, .] and emits result.json.
---

# Multi-Database Federated Search & Merge Provenance (`challenge-5c918ff0`)

Follow this 5-step protocol for `case.json`, `task.md`, and supplied Crossref/EuropePMC/OpenAlex/PubMed/arXiv/Scopus/WoS/IEEE/CNKI payloads, XMLs, RIS/BibTeX, CSV/TSVs, reference graphs, incremental imports, and PDFs. Write deliverables to `/app/output/result.json` with zero fabricated hits and zero live-remote claims.

---

## Step 1 — Inventory Sources, Native Query Translation & Import States

Run the zero-dependency multi-database normalizer and merger (auto-discovers `[explicit, /input, /app/input, ./input, ./materials, .]`, skipping hidden/dotfile dirs like `.DS_Store`, `._*`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/merge_multidb.py \
  --out /app/work/multidb_merge.json --md-out /app/work/multidb_report.md --emit-result --out-dir /app/output
```
Inspect `/app/work/multidb_merge.json` & `/app/work/multidb_report.md`:
- Verify `query_translation_matrix[]`: PubMed `[tiab]/[mh]/[dp]/[la]`, Scopus `TITLE-ABS-KEY(...) AND LANGUAGE(...)`, WoS `TS=(...) PY=(...) LA=(...)`, IEEE `"Document Title"/"Abstract"/"Index Terms"`, CNKI `TI=/AB=/KY=/YE=`, Embase `:ti,ab,kw`/`/exp`, OpenAlex `title_and_abstract.search`, arXiv `ti:/abs:/submittedDate`, Crossref `query.bibliographic` with strict Boolean `OR` precedence parentheses.
- Isolate `is_incremental_import: true` entries from federated query counts and flag `query_drift` or `missing_requested_database` in `uncertainties[]`.

---

## Step 2 — Normalize Heterogeneous Fields, Preprints & Errata

Map every record per [field-mapping-rules.json](references/field-mapping-rules.json):
- Standardize `doi`, `pmid`, `pmcid`, `arxiv_id` (strip `vN` for dedup), `authors[]`, `journal`, `year`, `publication_type`, `publication_stage`, and `abstract` (reconstruct OpenAlex inverted indices).
- Separate **`missing_in_source`** from **`unknown_unparsed`** (never coerce to `0`).
- Preserve `retracted_flag: true` (`RetractionIn` vs `RetractionOf`), flag `correction_or_erratum_flag: true`, and build `preprint_published_linkage[]` and `erratum_correction_links[]`.

---

## Step 3 — Transitive & Homonym-Guarded Deduplication + PRISMA Flow

1. Tier 1 (`doi`, `pmid`, `pmcid`, `arxiv_id` gated by `title_sim >= 0.55`) with transitive ID propagation.
2. Tier 2 (CJK/HTML-aware `norm_title` Jaccard `>= 0.86` + homonym-guarded `authors_compatible` surname & initial check + `|y1 - y2| <= 1`; never fuzzy-merge errata into targets).
3. Enforce deterministic PRISMA flow conservation in `merge_summary.prisma_reconciliation.prisma_flow`: `identified_total - duplicates_removed == records_screened` and `records_screened == records_included_primary + records_excluded_retracted + records_excluded_erratum_notices`.

---

## Step 4 — Coverage, Date & Language Bias Audit + Symmetric Status

1. Emit `source_coverage_summary[]` and `database_bias_and_dedup_audit` (`dedup_tier_breakdown`, `single_db_blind_spot_ratio`, `preprint_share_ratio`, `language_bias`, `date_coverage`, `coverage_bias`, `systematic_missing_fields_by_db`).
2. Declare offline boundaries (`live_remote_coverage: "not_checked_offline"`, `global_novelty_claim: false`).
3. Set `status="success", uncertainties=[]` on clean solvable cases; `status="partial"` when degradation, ID collision, missing requested DB, substantive field conflict, or query drift exists. Write strict RFC-8259 `/app/output/result.json` (`allow_nan=False`) per [output-schema.json](references/output-schema.json).

---

## Step 5 — Deterministic 12-Point Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_multidb_output.py \
  --merge-json /app/work/multidb_merge.json --out-dir /app/output --out /app/work/validation_report.json
```
Resolve any exit `1` (PRISMA equation imbalance, dedup tier mismatch, fabricated/ungrounded title, missing `field_provenance`, dropped conflict, ungrounded excerpt, false live/novelty claim, NaN/corrupt JSON, or placeholder text) until exit `0`.

## Reference Files
- [field-mapping-rules.json](references/field-mapping-rules.json), [multidb-playbook.md](references/multidb-playbook.md), [config-schema.json](references/config-schema.json), [output-schema.json](references/output-schema.json).
