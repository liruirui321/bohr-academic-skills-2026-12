# Systematic Literature Review Protocol Playbook (`challenge-51977f9b`, v2.0.0)

## 1. Five Core Failure Modes Prevented

1. **Query degeneration**: Never collapse a multi-concept review question into a single flat keyword list. Every `search_strategy` entry must declare `databases[]`, `search_fields[]`, `boolean_query`, `synonyms_and_controlled_terms[]`, `time_window`, `language_filter`, and `clause_intent`.
2. **Quiet criteria drift**: Lock inclusion (`I1..In`) and exclusion (`E1..Em`) clauses with explicit priority before screening. Any protocol adjustment must be logged in `uncertainties[]` (`protocol_amendment`).
3. **Opaque exclusions**: Every excluded record requires `decision_stage` (`title_abstract` or `full_text`), `violated_clause_id`, `exclusion_reason`, and `screener`.
4. **Empty quality appraisals**: Never summarize study quality with a bare label like `"high quality"`. Each included study must evaluate explicit dimensions (`selection_bias`, `measurement_validity`, `confounding_control`, `reporting_completeness`), attach a verbatim `evidence_locator`, and state `synthesis_weight_impact`.
5. **Unlinked synthesis claims & cherry-picking**: Every claim in `synthesis_claims[]` must reference `supporting_record_ids[]` (from `included_studies[]`), separate `direct_source_fact` from `bounded_inference` and `cannot_determine`, and adjudicate `conflicting_evidence_candidates[]` in `conflicting_evidence[]`.

## 2. Screening Flow Arithmetic Conservation

All counts in `screening_flow` must satisfy:
- `identified_raw >= duplicates_removed >= 0`
- `screened_title_abstract == identified_raw - duplicates_removed`
- `fulltext_assessed == screened_title_abstract - excluded_title_abstract`
- `included_count == fulltext_assessed - excluded_fulltext`
- `len(excluded_records) == excluded_title_abstract + excluded_fulltext`
- `len(included_studies) == included_count`

## 3. Non-Deadlocking Validation Model (V2)

- **Critical errors (`exit 1`)**: missing/invalid `result.json`, empty `result` or missing/empty required `output_contract` path, `case_id` mismatch when `case.json` provides one, or unreplaced placeholders (`TODO`, `TBD`, `FIXME`, `lorem ipsum`, `placeholder`, `[insert...`).
- **Advisory diagnostics (`warnings[]`, `exit 0`)**: PRISMA count mismatch, missing/undeclared exclusion clause ID, missing RoB dimensions, unlinked synthesis claim, ungrounded `verbatim_excerpt`, missing conflict adjudication, or global completeness overclaim.

## 4. Bounded Scope & Honesty Rules

- Distinguish **corpus facts** from **bounded inference** and **cannot-determine gaps**.
- When full texts are missing or locally restricted, retain records with `E_UNAVAILABLE_FULLTEXT` or flag in `uncertainties[]` rather than silently omitting them.
- Never claim `"all published studies worldwide"` or `"completed physical experiments"` when operating on bounded source records.
