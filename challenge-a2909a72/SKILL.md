---
name: academic-literature-search-planner
version: 1.0.0
description: >-
  Source-bound multi-round academic literature search, keyword expansion, cross-database
  deduplication, and provenance-audited ranking skill (challenge-a2909a72). Decomposes
  research questions into facet-structured queries, aligns Crossref/EuropePMC/publisher/local
  responses by DOI/PMID/PMCID/arXiv and normalized title-author-year keys, flags metadata
  conflicts and empty/rate-limited rounds, separates organizer-local incremental import states
  from query hits, and outputs ranked candidates with verbatim relevance evidence without
  fabricating citations or live remote recall.
---

# Academic Literature Search Planner (`challenge-a2909a72`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied source documents, Crossref/EuropePMC/publisher payloads, retained reference graphs, query logs, and incremental import state files). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate citations, unverified full-text claims, or live remote coverage.

---

## Step 1 — Decompose Research Question & Inventory Local Sources

Run the zero-dependency search planner & aligner first to inventory `/input`:
```bash
python3 -B /skills/weekly-skill/scripts/plan_and_align_search.py \
  --input-dir /input \
  --out /app/work/search_analysis.json \
  --md-out /app/work/search_report.md
```
Confirm from `/app/work/search_analysis.json`:
- `case_id`, `output_contract`, research question facets (`research_facets[]`), constraints (date range, language, document type, databases), and supplied query rounds.
- Actual local files discovered (PDFs, Crossref/EuropePMC/publisher JSON/XML, retained reference graphs, CSV/BibTeX, and `incremental_import_states`).
- **Never claim global remote recall or live database coverage** when running on frozen/local responses.

---

## Step 2 — Expand Terminology & Audit Query Planning

1. Map each research facet into core terms, domain synonyms, abbreviations, and cross-lingual equivalents using [search-playbook.md](references/search-playbook.md) and [facet-expansion-rules.json](references/facet-expansion-rules.json).
2. Audit supplied `query_rounds[]`:
   - Identify missing facets, `title_only` field narrowing, time-window mismatches, or zero-result / rate-limited rounds (`empty_or_error_rounds[]`).
   - Propose concrete, reproducible next-round Boolean queries (`planned_queries[]`) grounded in actual facet terms—never claim a proposed query was executed unless its payload exists in `/input`.

---

## Step 3 — Deduplicate Across Databases & Audit Metadata Conflicts

1. Deduplicate all retrieved records across Crossref, EuropePMC, publisher feeds, local PDFs, and `incremental_import_states` using `exact_doi`, `exact_pmid`, `exact_pmcid`, `exact_arxiv`, and `(norm_title, first_author_surname, year)` + fuzzy title similarity.
2. Verify arithmetic conservation:
   - `raw_hits_count == unique_candidates_count + duplicates_merged_count`
3. Preserve full multi-source provenance (`source_provenance[]`: `source_db`, `round_id`, `locator`) on every unique candidate.
4. Detect and log cross-source metadata conflicts (divergent publication years, titles, or missing DOI/authors) in `metadata_conflicts[]` and `uncertainties[]`—never overwrite conflicts silently.
5. Separate hits originating from `organizer_local_import` (`incremental_import_states`) from `query_round` retrieval.

---

## Step 4 — Score Relevance Transparently & Document Omissions

1. Score each unique candidate deterministically against research facets (`facet_coverage_score`, `matched_facets[]`, `missing_facets[]`) and rank candidates in descending order with deterministic tie-breaking (`facet_coverage_score` desc, `identifier_completeness` desc, `year` desc, `canonical_key` asc).
2. Attach verifiable relevance rationale (`relevance_basis`) grounded in title/abstract/PDF text actually present in `/input`.
3. Document any search gaps, empty rounds, inaccessible full texts, or source permission/rate-limit issues in `query_gaps[]` and `uncertainties[]`.
4. Assemble `/app/output/result.json` with `case_id`, all `output_contract` fields, `result`, `evidence[]` (verbatim excerpts grounded in local sources), `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_search_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/search_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (hit conservation mismatch, missing candidate provenance, missing relevance rationale, unflagged metadata conflict, ungrounded `verbatim_excerpt`, false live-remote claim, or placeholder text) until exit code `0`.

For query syntax templates, conflict resolution rules, and gap classification, read [search-playbook.md](references/search-playbook.md).
