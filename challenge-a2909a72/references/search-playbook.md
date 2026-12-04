# Academic Literature Search Playbook (`challenge-a2909a72`)

## 1. Facet Decomposition & Query Expansion
1. Decompose the research question into orthogonal facets (`research_object`, `method_or_intervention`, `context_or_population`, `outcome_or_property`, `constraints`).
2. For each facet, collect:
   - Exact domain terms
   - Synonyms and spelling variants (e.g., UK/US)
   - Standard acronyms and expanded forms
   - Cross-lingual equivalents when bilingual sources exist
3. Construct Boolean blocks: `(facet1_termA OR facet1_termB) AND (facet2_termA OR facet2_termB)`.
4. Avoid `title_only` searches when recall is critical; recommend `title_abstract_keywords` (`TITLE-ABS-KEY`) for broader recall.

## 2. Cross-Database Deduplication Priority
Merge records across Crossref, EuropePMC, publisher payloads, and local PDFs using strict tiers:
1. `exact_doi` (strip `https://doi.org/` / `http://dx.doi.org/`, lowercase)
2. `exact_pmid` / `exact_pmcid`
3. `exact_arxiv` (strip `v\d+` suffix for base identity)
4. `title_author_year` (`norm_title` + `first_author_surname` + `year`, or title Jaccard >= 0.88 when surname matches)

## 3. Metadata Conflict Policy
When merged sources disagree on `year` (difference >= 1), `title` (Jaccard < 0.80), or `venue`:
- Record both values with their `source_db` in `metadata_conflicts[]`.
- Add an entry to `uncertainties[]` referencing `canonical_key`.
- Never silently overwrite one source's metadata with another without logging provenance.

## 4. Transparent Relevance Ranking
Rank deduplicated candidates deterministically:
1. `facet_coverage_score`: fraction of active research facets matched in title/abstract/keywords/PDF text (`0.0` to `1.0`).
2. `identifier_completeness`: count of verified identifiers (`doi`, `pmid`, `pmcid`, `arxiv_id`).
3. `year` descending (if available), then `canonical_key` ascending for deterministic tie-breaking.

## 5. Honest Gap & Offline Reporting
- Empty rounds, 429 rate limits, or permission errors must appear in `empty_or_error_rounds[]` and `uncertainties[]`.
- Separate `organizer_local_import` (`incremental_import_states`) from `query_round` retrieval.
- Set `boundary_disclosure.live_remote_coverage = "not_checked_offline"` whenever operating on local snapshots/payloads.
