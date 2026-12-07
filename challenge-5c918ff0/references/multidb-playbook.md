# Multi-Database Federated Search Playbook (`challenge-5c918ff0`)

## 1. Native Query Translation & Degradation
- Translate concepts and year bounds into each database's native grammar in `query_translation_matrix[]`:
  - **Scopus**: `TITLE-ABS-KEY(...) AND PUBYEAR > {y0-1} AND PUBYEAR < {y1+1}`
  - **arXiv**: `(ti:"..." OR abs:"...") AND submittedDate:[YYYY01010000 TO YYYY12312359]`
  - **Crossref**: `query.bibliographic=...&filter=from-pub-date:...,until-pub-date:...`
  - **OpenAlex**: `filter=title_and_abstract.search:...,publication_year:...`
  - **PubMed / EuropePMC / CNKI / Embase**: `[tiab]/[mh]/[dp]`, `TITLE_ABS:/PUB_YEAR:`, `TI=/AB=/YE=`, `:ti,ab,kw /py`.
- Detect `query_drift` whenever a source uses another DB's field tags or drops target concepts.
- Isolate `incremental_import_states[]` (`is_incremental_import: true`) from federated query counts.
- Any database returning `rate_limited`, `unavailable`, `schema_changed`, or `partial_timeout` must generate an entry in `uncertainties[]`.

## 2. Field Normalization, Preprint & Erratum Linkage
- Canonical fields: `doi`, `pmid`, `pmcid`, `arxiv_id`, `title`, `authors`, `journal`, `year`, `publication_type`, `abstract`.
- Precedence (highest to lowest): `publisher` > `crossref` > `europepmc` > `pubmed` > `openalex` > `scopus` > `arxiv` > `cnki` > `organizer_local_import` > `csv_export`.
- Distinguish `missing_in_source` (key absent/empty) from `unknown_unparsed` (present but unparseable).
- Populate `preprint_published_linkage[]` (merged or `is-preprint-of`/`has-preprint` pairs) and `erratum_correction_links[]` (Crossref `update-to` or PubMed `CommentsCorrectionsList` `ErratumIn`/`RetractionIn`). Never fuzzy-merge an erratum notice into its target paper.

## 3. Deduplication, Bias Audit & Conservation
- Exact ID match (`doi`, `pmid`, `pmcid`, `arxiv_id`) requires title Jaccard `>= 0.55`; otherwise flag `identifier_conflict`.
- Fuzzy fallback requires CJK-aware title Jaccard `>= 0.86` with compatible first-author surname and year (`|y1 - y2| <= 1`).
- Emit `database_bias_and_dedup_audit` summarizing dedup tier counts, `single_db_blind_spot_ratio`, `preprint_share_ratio`, and `systematic_missing_fields_by_db`.
- Conservation invariant: `raw_total_records - duplicates_merged_count == merged_unique_records`.
