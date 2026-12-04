# Research-Question-Driven Search Playbook (`challenge-e7598a44`)

## 1. Six-Facet Question Decomposition
Every complex research question must be decomposed into explicit `subquestions[]`, each capturing:
- `object`: target material, population, system, or molecule
- `mechanism`: biological, chemical, or physical pathway/process
- `method`: experimental assay, simulation, or analytical protocol
- `time_window`: declared temporal bounds
- `comparison`: baseline, control, or competing approach
- `evidence_requirement`: required evidence level (e.g., quantitative kinetic measurement, clinical endpoint)

## 2. Dependency-Aware Query Planning & Term Expansion
- Label each planned query as `prerequisite` (defines scope/definitions for downstream queries) or `parallel`.
- Record controlled `term_expansions[]` (synonyms, abbreviations, cross-lingual variants) with explicit exclusion/drift filters.

## 3. Iterative Tracking & Stopping Gate
- Track each retrieval round's `new_evidence_hits`, `duplicate_hits`, and `is_diminishing_return`.
- Never claim `evidence_sufficient` if any subquestion remains `partial_gap`, `unsupported_in_snapshot`, or `conflicting_evidence` without resolution.
- Preserve finite-snapshot honesty (`live_database_recall: "not_checked_offline"`, `human_review_fabricated: false`).
