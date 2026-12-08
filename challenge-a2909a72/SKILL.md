---
name: academic-literature-search-planner
version: 2.0.0
description: >-
  Source-bound multi-round academic literature search, synonym/facet expansion,
  cross-database deduplication, I/E screening audit, reference-graph tracking,
  and provenance-audited ranking skill (challenge-a2909a72). Aligns Crossref,
  EuropePMC, BibTeX/RIS/XML, CSV/TSV, PDFs, and organizer incremental imports
  without fabricating citations or claiming unverified live remote coverage.
---

# Academic Literature Search Planner (`challenge-a2909a72`)

Execute this 5-step protocol on `/input/case.json`, `/input/task.md`, and local search payloads (JSON/JSONL/XML/BibTeX/RIS/CSV/TSV/PDF) plus `incremental_import_states`. Work under `/app/work`, write final deliverables to `/app/output/result.json` (plus only paths explicitly required by `output_contract`—zero unrequested sidecars), and **never** fabricate citations, unverified full-text claims, or live remote recall.

## Step 1 — Inventory Corpus, Decompose Facets & Expand Terms
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/plan_and_align_search.py \
  --input-dir /input \
  --out /app/work/search_analysis.json \
  --md-out /app/work/search_report.md
```
Inspect `/app/work/search_analysis.json`:
- Verify `case_id`, `research_facets[]` (core terms + acronyms, US/UK spelling, hyphenation, cross-lingual variants via [facet-expansion-rules.json](references/facet-expansion-rules.json)), `constraints`, and `query_plan.query_syntax_variants`.
- Audit `query_gaps[]` and `empty_or_error_rounds[]` (missing facets, `title_only` field narrowing, time-window mismatches, or 429/empty rounds); propose reproducible next-round Boolean queries without claiming unexecuted queries ran.

## Step 2 — Deduplicate & Audit Cross-Source Metadata Conflicts
1. Merge records across Crossref, EuropePMC, BibTeX/RIS/XML, CSV/TSV, and `incremental_import_states` via tiered keys: `exact_doi`, `exact_pmid`, `exact_pmcid`, `exact_arxiv`, `exact_title_author`, `edition_or_preprint_duplicate`, and `fuzzy_title_author`.
2. Enforce exact hit conservation: `raw_hits_count == unique_candidates_count + duplicates_merged_count`.
3. Preserve full `source_provenance[]` (`source_db`, `round_id`, `source_channel`, `locator`), separating `query_round` from `organizer_local_import`.
4. Log divergent years, titles, or missing fields in `metadata_conflicts[]` and `uncertainties[]`—never silently overwrite conflicting metadata.

## Step 3 — Screen Inclusion/Exclusion, Reference Graph & Rank
1. Record `inclusion_exclusion_audit[]` and `inclusion_exclusion_summary` with explicit reason codes (`INCLUDED_MATCH`, `E_OUTSIDE_TIME_WINDOW`, `E_WRONG_LANGUAGE`, `E_EXCLUDED_DOC_TYPE`, `E_ZERO_FACET_MATCH`).
2. Rank unique candidates deterministically (`included` first, `facet_coverage_score` desc, `matched_terms` desc, `in_corpus_citation_count` desc, `identifier_completeness` desc, `year` desc, `canonical_key` asc) with verbatim `relevance_basis`.
3. Inspect `retained_reference_graph.unretrieved_snowball_refs[]` for backward-citation leads (marked `retrieved: false`) without inventing unretrieved paper details.

## Step 4 — Assemble `/app/output/result.json` & Status Rules
Include `case_id`, all `output_contract` fields, `status`, `status_reason`, `result` (`query_plan`, `dedup_summary`, `inclusion_exclusion_summary`, `inclusion_exclusion_audit`, `ranked_candidates`, `retained_reference_graph`, `metadata_conflicts`, `query_gaps`, `coverage_risk_report`, `boundary_disclosure`), `evidence[]` (verbatim excerpts in `/input`), and `uncertainties[]`.

| Condition | Required `status` | Mandatory Guardrail |
| --- | --- | --- |
| Clean solvable corpus, zero gaps/conflicts | `"success"` | Never over-mark `partial` for offline disclosure alone |
| Empty/429 rounds, `title_only`, conflicts, corrupt input | `"partial"` | Log exact gap in `query_gaps[]` / `uncertainties[]` |
| Zero records and zero PDFs discovered | `"cannot_determine"` | Do not fabricate citations or recall |

Always set `boundary_disclosure.live_remote_coverage = "not_checked_offline"` on local snapshots.

## Domain Red-Flags & Coverage Risk Audit
- **No Hallucinated Papers**: Every candidate and `retained_reference_graph` lead must trace to `/input`; unretrieved snowball references stay `retrieved: false`.
- **No Silent Overwrites**: Keep all conflicting years/titles in `metadata_conflicts[]` with `source_db`.
- **No Unrequested Sidecars**: Only `/app/output/result.json` plus explicit `output_contract` paths belong in `/app/output/`.
- **Coverage Bias Disclosure**: Record queried databases, time-window/language bounds, and narrow-field blind spots in `coverage_risk_report`.

## Step 5 — Validate Deterministically Before Delivery
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_search_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/search_analysis.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (hit conservation mismatch, missing provenance or `relevance_basis`, ungrounded `verbatim_excerpt`, false live-remote claim, or placeholder text) until `valid: true` (`exit 0`).

- **References**: [search-playbook.md](references/search-playbook.md) | [facet-expansion-rules.json](references/facet-expansion-rules.json) | [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
