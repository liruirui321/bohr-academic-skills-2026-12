# Citation Tracing & Related-Work Discovery Playbook (`challenge-60a8202d`)

## 1. Direction-Aware Graph Semantics
- `cites_backward`: Paper A cites Paper B (`A -> B`), tracing methodological or dataset origins.
- `cited_by_forward`: Paper C cites Seed/Node A (`C -> A`), tracing follow-up improvements, replications, or critiques.
- `co_citation` / `bibliographic_coupling`: Parallel relatedness computed from shared citers or shared references, always explaining the shared anchor papers (`shared_anchors[]`).

## 2. Canonical Identity & Version Consolidation
- Merge preprints, conference papers, journal articles, and supplements into one `canonical_node_id` when identifiers match (with title Jaccard `>= 0.55`) or `(norm_title, first_author_surname, year)` matches (`>= 0.86`).
- Maintain `raw_node_count >= canonical_node_count`.

## 3. Multi-Hop Path Explanation & Stopping Criteria
- Record shortest verified paths (`citation_paths[]`) from seed nodes with hop-by-hop `direction`, `edge_type`, and `source_db`.
- Stop expansion when max hop budget is reached, new canonical nodes per wave drop to 0, or local retained graph ends (`live_remote_coverage: "not_checked_offline"`).
