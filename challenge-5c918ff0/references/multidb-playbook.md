# Multi-Database Federated Search Playbook (`challenge-5c918ff0`)

## 1. Query Orchestration & Degradation
- Record each database's adapted syntax (`query_string`, `fields_targeted`, `page_budget`, `degradation_status`) in `source_execution_log[]`.
- Isolate `incremental_import_states[]` (organizer-local ingestions) from live/snapshot database queries so import gains are never misattributed to federated query adaptation.
- Any database returning `rate_limited`, `unavailable`, `schema_changed`, or `partial_timeout` must generate an entry in `uncertainties[]`.

## 2. Field Normalization & Precedence
- Canonical fields: `doi`, `pmid`, `pmcid`, `arxiv_id`, `title`, `authors`, `journal`, `year`, `publication_type`, `abstract`.
- Default deterministic precedence (highest to lowest): `publisher_local` > `crossref_local` > `europepmc_local` > `local_snapshot` > `csv_export` > `unspecified`.
- Distinguish `missing_in_source` (key absent/empty in source payload) from `unknown_unparsed` (present but unparseable).

## 3. Deduplication, Conflict Logging & Conservation
- Exact ID match (`doi`, `pmid`, `pmcid`, `arxiv_id`) requires title Jaccard `>= 0.55`; otherwise flag `identifier_conflict`.
- Fuzzy fallback requires title Jaccard `>= 0.86` with compatible first-author surname and year (`|y1 - y2| <= 1`).
- Every merged record retains `source_dbs[]`, `field_provenance` (mapping each populated canonical field to its winning source DB), and any `field_conflicts[]`.
- Conservation invariant: `raw_total_records - duplicates_merged_count == merged_unique_records`.
