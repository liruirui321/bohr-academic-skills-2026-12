---
name: academic-literature-search-planner
version: 2.0.0
description: >-
  Bilingual (CN+EN) source-bound academic literature search skill (challenge-a2909a72).
  Auto-discovers Crossref/EuropePMC/publisher payloads, retained reference graphs, PDFs,
  and incremental import states; generates a multi-facet Boolean + synonym/MeSH matrix;
  performs exact/fuzzy cross-DB deduplication with arithmetic hit conservation; audits
  metadata conflicts and empty/rate-limited rounds; and dynamically honors output_contract
  into /app/output/result.json without validator deadlocks.
---

# Academic Literature Search Planner / 学术文献检索规划与去重 (`challenge-a2909a72`)

Execute reproducible, source-bound academic literature search across local search round payloads (Crossref/EuropePMC/publisher), retained reference graphs, PDFs, and `incremental_import_states`. Work under `/app/work`, deliver `/app/output/result.json` (with `case_id` and every `output_contract` field), and **never** fabricate citations, full-text claims, or live remote recall.

> **Four Core Guarantees / 四大核心准则**
> 1. **分面扩词成矩阵 (Multi-Facet Boolean & Synonym/MeSH Matrix)**: Decompose the topic into orthogonal facets, expand synonyms/abbreviations/hyphenations/CN-EN equivalents, and generate DB-ready Boolean queries (`pubmed_mesh_tiab`, `europepmc_title_abs`, `general_boolean`).
> 2. **跨库去重守恒 (Exact Hit Conservation)**: Deduplicate by `DOI` -> `PMID` -> `PMCID` -> `arXiv` -> `(norm_title, first_author_surname, year)` and enforce `raw_hits_count == unique_candidates_count + duplicates_merged_count`.
> 3. **冲突与导入隔离 (Conflict & Import Isolation)**: Preserve `source_provenance[]` on every candidate, log divergent year/title values in `metadata_conflicts[]` without silent overwriting, and isolate `organizer_local_import` from `query_round` hits.
> 4. **缺口与离线诚实 (Gap & Boundary Honesty)**: Flag `title_only` field traps, `429`/empty rounds, and missing fields; always set `live_remote_coverage: "not_checked_offline"` when running on local snapshots.

---

## Fast 4-Step Execution Workflow / 四步高效工作流

### Step 1 — Run Multi-Facet Planner & Cross-DB Aligner (`< 1s`)
Run the auto-discovering planner (checks `/input`, `/app/input`, `./input`, or `cwd`, and tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/plan_and_align_search.py \
  --out /app/work/search_analysis.json \
  --md-out /app/work/search_report.md
```
Inspect `/app/work/search_analysis.json`:
- `query_plan.facet_synonym_matrix[]` & `multi_db_boolean_queries`: ready-to-run Boolean clauses per facet & DB.
- `dedup_summary`: `raw_hits_count`, `unique_candidates_count`, `duplicates_merged_count`.
- `ranked_candidates[]`: deterministically ranked (`facet_coverage_score` desc, `identifier_completeness` desc, `year` desc, `canonical_key` asc) with `source_provenance[]` and `relevance_basis`.
- `metadata_conflicts[]`, `query_gaps[]`, and `uncertainties[]`.

---

### Step 2 — Audit Query Gaps, Conflicts & Verbatim Evidence
Consult [search-playbook.md](references/search-playbook.md) and [facet-expansion-rules.json](references/facet-expansion-rules.json). Optionally write `/app/work/search_notes.json` to attach additional verbatim `evidence[]` or refined `uncertainties[]`:

| Failure Mode / 常见失效 | Required Handling / 规范处置 | Forbidden / 严格禁止 |
| --- | --- | --- |
| **Narrow `title_only` round** | Flag in `query_gaps`, propose expanded `title_abstract` Boolean query | Claiming proposed query was executed without local payload |
| **Empty / `429` round** | Record `empty_result` / `api_or_rate_limit_error` in `query_gaps` & `uncertainties` | Fabricating hits or hiding failed rounds |
| **Cross-DB year/title conflict** | Log both `{source_db, value}` entries in `metadata_conflicts[]` | Silently overwriting conflicting metadata |
| **Offline snapshot** | Keep `live_remote_coverage: "not_checked_offline"` | Claiming `"100% global literature recall"` |
| **Missing DOI/year/author** | Record in `missing_fields[]`, fall back to title-author key | Guessing or inventing DOIs/years |

---

### Step 3 — Assemble `/app/output/result.json` & Report (`< 1s`)
Run the builder to emit `/app/output/result.json`, `/app/output/search_report.md`, and dynamically populate **every** field/path in `case.json`'s `output_contract`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_search_output.py \
  --out-dir /app/output
```
Verify `/app/output/result.json` includes `case_id`, `status`, `status_reason`, `result` (`query_plan`, `dedup_summary`, `ranked_candidates`, `metadata_conflicts`, `query_gaps`, `boundary_disclosure`), `evidence[]`, and `uncertainties[]`.

---

### Step 4 — Run Non-Deadlocking Diagnostic Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_search_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- `critical_errors` (causes `exit 1`): missing/invalid `/app/output/result.json`, empty deliverable/`result`, `case_id` mismatch, missing required `output_contract` path file, or `TODO`/`TBD`/`FIXME` placeholders. Fix immediately if non-empty.
- `warnings` (advisory only, `exit 0`): dedup conservation mismatch, duplicate `canonical_key`, missing `source_provenance`/`relevance_basis`, broken rank order, false live recall claim, or ungrounded `verbatim_excerpt`. Review once without looping.

---

## Deduplication & Deterministic Ranking / 去重与确定性排序规则

1. **Identity Alignment Priority**: `exact_doi` -> `exact_pmid` -> `exact_pmcid` -> `exact_arxiv` -> `exact_title_author` -> `fuzzy_title_author` (`jaccard >= 0.88` + surname match).
2. **Ranking Sort Key**: `facet_coverage_score` desc -> `identifier_completeness` desc -> `year` desc -> `canonical_key` asc.
3. **Channel Isolation**: Tag `source_provenance[].source_channel` as `query_round` vs `organizer_local_import` so local imports are never miscounted as active search recall.
4. **Multi-DB Query Templates**:
   - `general_boolean`: `("term1" OR "syn1") AND ("term2" OR "syn2")`
   - `pubmed_mesh_tiab`: `("term1"[Title/Abstract] OR "syn1"[Title/Abstract]) AND ...`
   - `europepmc_title_abs`: `(TITLE:"term1" OR ABSTRACT:"term1") AND ...`
5. **Hit Conservation**: Always verify `raw_hits_count == unique_candidates_count + duplicates_merged_count` and never fabricate DOIs, abstracts, or global novelty claims.

---

## Status Machine & Output Contract / 状态机与输出契约

| `status` | Condition | Action |
| --- | --- | --- |
| `success` | Candidates deduplicated & ranked, zero conflicts/empty rounds/gaps | Emit complete `/app/output/result.json` + report |
| `partial` | `metadata_conflicts`, `query_gaps` (`429`/empty/`title_only`), or missing DOI/abstracts | Deliver ranked candidates honestly; flag gaps in `uncertainties[]` |
| `cannot_determine` | No query, facets, or search records supplied | Do NOT invent literature; report missing inputs |
| `failed` | Input files corrupted/unreadable | Report exact file and error |

- **Output Paths**: `/app/output/result.json` + `/app/output/search_report.md` (and any custom path in `output_contract`).
- **Dynamic Contract**: `build_search_output.py` automatically preserves `case_id` and populates every field listed in `output_contract`.
- **Zero Deadlock**: `validate_search_output.py` exits `0` whenever `critical_errors` is empty, reporting domain/style diagnostics in `warnings`.
- **References**: [search-playbook.md](references/search-playbook.md) | [facet-expansion-rules.json](references/facet-expansion-rules.json) | [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
