# Research-Question-Driven Search Playbook (`challenge-e7598a44`)

## 1. Structured PICO/PECO & Six-Facet Question Decomposition
Every complex research question must be decomposed into:
- **PICO/PECO + Methodological Facets (`pico_decomposition[]`)**:
  - `population`: target material, organism, clinical cohort, or device
  - `intervention_or_method`: treatment, coating, assay, exposure, or computational protocol
  - `comparator`: baseline, uncoated control, or competing benchmark
  - `outcome`: quantitative endpoint or mechanistic response
  - `constraints`: temporal bounds (`time_window`), study design, or setting limits
- **Subquestion Six-Facet Contract (`subquestions[].facets`)**: `object`, `mechanism`, `method`, `time_window`, `comparison`, `evidence_requirement`.

## 2. Zero-Facet-Drop Boolean Query Mapping & Iterative Refinement
- Map every required PICO facet to an `OR`-grouped synonym/MeSH clause, and combine all required facets with `AND` (`zero facet drop`).
- Label each planned query as `prerequisite` or `parallel`.
- Diagnose each round's recall/precision trade-off (`round_diagnostics[]`):
  - `overly_narrow_zero_hit`: broaden via controlled MeSH/domain `OR` synonyms while keeping `AND` facets intact.
  - `noisy_low_precision`: restore dropped `AND` facets and bind terms to `[Title/Abstract]`.
  - `diminishing_return_spin`: when `new_evidence_hits == 0`, stop repeating synonyms and escalate to snowballing or manual review.

## 3. Question-Facet Coverage Matrix & Grounded Stopping Gate
- In `record_facet_matrix[]`, distinguish records satisfying **all** required facets (`full_facet_match`) from partial records (`partial_facet_match` with explicit `missing_facets[]`) and off-topic noise.
- Quarantine synthetic duplicate/conflict fixtures (`is_synthetic_fixture: true`) as input fixtures to audit, never as expected answers.
- Never claim `evidence_sufficient` if any subquestion or required facet has an unresolved gap or conflict; never fabricate live database recall (`live_database_recall: "not_checked_offline"`) or human sign-off (`human_review_fabricated: false`).
