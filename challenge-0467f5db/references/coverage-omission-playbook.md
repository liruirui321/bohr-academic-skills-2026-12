# Search Coverage & Omission Analysis Playbook (`challenge-0467f5db`, v2.0.0)

## 1. Core Invariants (Four Anti-Patterns Blocked)

1. **Never define the denominator from retrieved results ("以结果定义分母")**:
   - `eligible_reference_count` comes exclusively from `frozen_reference_set` (seed sets, reviews, retained reference graphs).
   - `covered_count + omitted_count == eligible_reference_count` is enforced deterministically.
2. **Never discard missed reference items as "irrelevant" ("把没找到当作不相关")**:
   - Every item in `frozen_reference_set` receives `covered` or `omitted` status and explicit anchor/seed tagging (`is_anchor`).
3. **Never give vague omission attributions ("归因泛泛")**:
   - Pinpoint `attributed_query_id`, `attributed_field`, `attributed_source`, `leakage_axis`, and verbatim `root_cause_evidence`.
4. **Never report empty synonym-spinning as omission reduction ("补检空转")**:
   - If `new_unique_hits == 0` in a `supplemental_query`, `is_empty_spin` must be `true` and `reported_omission_decreased` `false`.

## 2. Recall Audit Extensions (V2)

- **Anchor / Seed-Set Recall (`anchor_seed_recall`)**: Report `anchor_covered / anchor_total` separately so missing a landmark paper is never masked by high overall recall.
- **PICO / Concept Facet Matrix (`pico_concept_coverage_matrix`)**: Map query terms against PICO/concept facets to detect missing concept blocks or unqueried synonyms.
- **Per-Database Unique Contribution (`database_contribution_matrix`)**: Order-independent `db_recall_rate`, `unique_covered_count`, `unique_marginal_recall`, `leave_one_out_recall_drop`, and `precision_proxy`.
- **Citation Snowballing vs. Keyword Blindspots (`snowballing_analysis`)**: Traverse 1-hop backward references and forward citations from keyword-covered hits across the local `reference_graph` to quantify `keyword_blindspot_rescue_rate` and `unreached_by_keyword_and_snowball_ids`.
- **Leakage Attribution & Precision-Guarded Queries**: Attribute `time_window`, `language_filter`, `preprint_filter`, `search_field`, `vocabulary_synonym`, `database_coverage`, `screening_filter`, and `incremental_import` leakage, and propose precision-guarded Boolean expansions (keeping core PICO `AND` intersection + `[Title/Abstract]` scoping).

## 3. Clean vs. Partial Status Rules

- Set `status: "success"` when local inputs are readable, denominator is non-zero, and no anomalies (`retracted_or_unavailable`, `identifier_anomaly_or_conflict`, `empty_spin_round`, `scanned_pdf_needs_ocr`, `incremental_import_pending`) block complete audit. Always state `live_remote_coverage: "not_checked_offline"` in `local_boundary` without falsely marking clean local cases as `"partial"`.
