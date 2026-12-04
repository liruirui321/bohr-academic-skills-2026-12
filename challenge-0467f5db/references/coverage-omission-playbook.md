# Search Coverage & Omission Analysis Playbook (`challenge-0467f5db`)

## 1. Core Invariants (Four Anti-Patterns Blocked)

1. **Never define the denominator from retrieved results ("以结果定义分母")**:
   - `eligible_reference_count` must come exclusively from the frozen known-reference set (`reference_set` / review bibliography / retained reference graph / seed list).
   - `covered_count + omitted_count == eligible_reference_count` is enforced deterministically.
2. **Never discard missed reference items as "irrelevant" ("把没找到当作不相关")**:
   - Every item in `frozen_reference_set` receives a status: `covered`, `omitted`, or `ineligible_with_reason` (e.g., explicitly retracted/out-of-scope per case criteria).
3. **Never give vague omission attributions ("归因泛泛")**:
   - Each item in `omitted_items[]` must pinpoint at least one concrete mechanism: `query_id`, `search_field`, `time_window`, `source_db`, or `identifier_issue`, backed by verbatim query/metadata evidence.
4. **Never report empty synonym-spinning as omission reduction ("补检空转")**:
   - Each supplementary search round logs `new_unique_hits`, `duplicate_hits`, and `cumulative_coverage_rate`.
   - If `new_unique_hits == 0`, `is_empty_spin` is `true` and omission has **not** decreased.

## 2. Reference Set Freezing & Matching Tiers

- **Tier 1 (`exact_doi`)**: Case-insensitive stripped DOI (`https://doi.org/` prefix removed, trimmed).
- **Tier 2 (`exact_pmid` / `exact_pmcid` / `exact_arxiv`)**: Canonicalized numeric/string IDs.
- **Tier 3 (`title_author_year_match`)**: Lowercased alphanumeric title (stop-punctuation stripped) + normalized first-author surname + exact publication year (`±1` year flagged as `year_drift_warning`).
- **Conflict Handling**: If a Tier-1 ID matches a record whose normalized title similarity is `< 0.55`, do **not** auto-merge; flag `identifier_anomaly_or_conflict` in `uncertainties[]`.

## 3. Incremental Import States vs. Query Gains

In organizer-local source-bound cases, input payloads may contain `incremental_import_state` snapshots (e.g., Wave 1 local batch vs. Wave 2 imported Crossref/EuropePMC/publisher records).
- Always separate **corpus expansion via local import** (`source_import_gain`) from **search-strategy improvement via query reformulation** (`query_strategy_gain`).
- Never claim global live remote coverage or latest-publication novelty when operating solely on frozen local files.

## 4. Stopping Criteria for Supplementary Search

Stop supplementary rounds and document residual omissions when any of the following hold:
1. All recoverable categories (`query_synonym_miss`, `field_restriction_too_narrow`, `time_window_truncation`) have been tested and marginal gain drops to `0` across two distinct strategy axes.
2. Remaining omissions belong exclusively to `source_db_not_indexed`, `retracted_or_unavailable`, or `incremental_import_pending` outside the authorized local corpus.
3. Execution or query budget defined by `case.json` is reached.
