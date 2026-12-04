# Systematic Literature Review Protocol Playbook (`challenge-51977f9b`)

## 1. Five Core Failure Modes Prevented

1. **Query degeneration**: Never collapse a multi-concept review question into a single flat keyword list. Every `search_strategy` entry must declare `databases[]`, `search_fields[]`, `boolean_query`, `synonyms_and_controlled_terms[]`, `time_window`, and `language_filter`.
2. **Quiet criteria drift**: Lock inclusion (`I1..In`) and exclusion (`E1..Em`) clauses with explicit priority before screening. Any protocol adjustment must be logged in `uncertainties[]` (`protocol_amendment`).
3. **Opaque exclusions**: Every excluded record requires `decision_stage` (`title_abstract` or `full_text`), `violated_clause_id`, `exclusion_reason`, and `screener`.
4. **Empty quality appraisals**: Never summarize study quality with a bare label like `"high quality"`. Each included study must evaluate explicit dimensions (`selection_bias`, `measurement_validity`, `confounding_control`, `reporting_completeness`), attach an `evidence_locator`, and state how quality affects synthesis weight.
5. **Unlinked synthesis claims**: Every claim in `synthesis_claims[]` must reference `supporting_record_ids[]` (from `included_studies[]`), separate direct observations from bounded inferences, and register counter-evidence in `conflicting_evidence[]`.

## 2. Screening Flow Arithmetic Conservation

All counts in `screening_flow` must satisfy:
- `identified_raw >= duplicates_removed >= 0`
- `screened_title_abstract == identified_raw - duplicates_removed`
- `fulltext_assessed == screened_title_abstract - excluded_title_abstract`
- `included_count == fulltext_assessed - excluded_fulltext`
- `len(excluded_records) == excluded_title_abstract + excluded_fulltext`
- `len(included_studies) == included_count`

## 3. Bounded Scope & Honesty Rules

- Distinguish **corpus facts** from **reasonable inference** and **cannot-determine gaps**.
- When full texts are missing or locally restricted, retain records with `E_UNAVAILABLE` or flag in `uncertainties[]` rather than silently omitting them.
- Never claim `"all published studies worldwide"` or `"completed physical experiments"` when operating on bounded source records.
