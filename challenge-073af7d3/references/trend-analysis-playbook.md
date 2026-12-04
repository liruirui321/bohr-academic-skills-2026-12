# Research Frontier & Trend Analysis Playbook (`challenge-073af7d3`)

## 1. Arithmetic & Year-Provenance Conservation
- Deduplicate records by DOI -> PMID -> `(norm_title, year)` before counting annual output.
- Track `date_stage` (`published_print`, `online_first`, `preprint`, `unknown_year`).
- Enforce exact conservation: `sum(y.record_count for y in temporal_trends) + unknown_year_count == deduplicated_record_count`.

## 2. Guarding Against False Trends & False Gaps
1. **Small-N Fluctuations**: Any year with `record_count < 5` cannot be labeled `sustained_inflection` without multi-year continuity and must carry a `small_sample_warning` in `uncertainties[]`.
2. **Terminology Drift vs. Conceptual Emergence**: Verify whether rising keywords reflect a genuinely new method/problem (`emerging`) or merely renaming of existing concepts (`terminology_drift`).
3. **Multi-Criteria Representative Works**: Cover every defined time slice using explicit `selection_criterion` labels (`foundational_method`, `high_citation_anchor`, `recent_frontier_shift`, `contradictory_benchmark`, `long_tail_originator`).
4. **Exclusion-Backed Research Gaps**: Every item in `research_gaps[]` must provide `search_scope_checked`, `exclusion_evidence`, and `supporting_record_ids[]`—never equate unretrieved literature to a scientific gap.
