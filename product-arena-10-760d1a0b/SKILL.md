---
name: literature-kg-builder
version: 2.0.0
description: >-
  Evidence-bound multi-paper scientific literature knowledge graph builder &
  multi-hop query engine (product-arena-10-760d1a0b, Reading 15). Isolates
  independent study metadata and JATS paragraph provenance, normalizes entities
  and aliases while auditing non-merge conflicts, extracts directional relations,
  runs >=3 verifiable multi-hop Cypher/JSON queries, and writes
  /app/output/result.json + knowledge_graph.{json,cypher} without retry traps.
---

# Literature Knowledge Graph Builder (V2 / 文献知识图谱构建)

Use this **4-step workflow** to extract provenance-bound entities and directional relations across multiple scientific papers, audit alias merges vs non-merge conflicts, run `>=3` multi-hop graph queries, and deliver **`/app/output/result.json`** + queryable graph files cleanly.

**Core Rules / 核心红线:**
1. **Final Output Path**: Always write **`/app/output/result.json`** (plus queryable `knowledge_graph.json` and `knowledge_graph.cypher`), keeping `case_id` verbatim when `case.json` is present.
2. **Honor Live `output_contract`**: Emit `status` (`"answered"` | `"partial"` | `"insufficient_evidence"` | `"input_error"`), `result`, `claims`, `evidence`, and `uncertainties`.
3. **Strict Paper & Metadata Isolation / 严禁跨篇混用**: Root `DOI`/`title`/`authors` belong ONLY to Paper 1—never apply them to Paper 2. Multiple formats of the same paper (e.g., `secondary-material.json` + `secondary-publisher.xml`) share one `source_id` and do NOT count as cross-paper evidence.
4. **Pagination & Boundary Honesty / 严禁编造页码**: When `has_pdf_pages: false` (JATS XML/JSON), cite `paragraph_id` + `section`—never invent a synthetic `page: 1` as an original PDF page. Never infer omitted figure pixels or supplementary numbers.

---

## Step 1 — Auto-Discover Corpus & Isolate Paper Boundaries (盘点语料与隔离来源)

Run the corpus inspector (auto-discovers `/input`, `/app/input`, `./input`, or `cwd`; works with or without `case.json`; supports `corpus-manifest.json`, `material.json`, `primary-material.json`, `secondary-material.json`, `secondary-publisher.xml`, PDF, and Markdown):

```bash
python3 -B /skills/weekly-skill/scripts/inspect_corpus.py \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md
```
Inspect `/app/work/corpus_index.json`:
- Verify independent `documents[]` (`source_id`, `doi`, `title`, `authors`, `has_pdf_pages`).
- Review exact `paragraph_id`s and `section` labels for provenance grounding.

---

## Step 2 — Extract Paper-Scoped Entities, Directional Relations & Non-Merge Conflicts (实体抽取、关系与防混淆审计)

Draft `/app/work/kg_draft.json` (or refine the automated baseline from Step 3) following these strict constraints:
1. **Entities (`nodes[]`)**: Extract explicitly named entities (`Sample`, `Method`, `Material`, `Dataset`, `Metric`, `Task`, `Researcher`, `Concept`). Every node carries `node_id`, `canonical_name`, `entity_type`, `source_ids[]`, `aliases[]`, `scope` (`"paper_scoped_instance"` vs `"cross_paper_concept"`), and `provenance[]` (`source_id`, `paragraph_id`, `section`, `verbatim_excerpt`).
2. **Directional Relations (`edges[]`)**: Use controlled relation types (`USES`, `APPLIES_TO`, `EVALUATED_ON`, `MEASURED_BY`, `OUTPERFORMS`, `COMPARES_WITH`, `SUPPORTS`, `CONTRADICTS`, `PART_OF`, `CAUSES_OR_ASSOCIATED_WITH`) with explicit `conditions` and `assertion_origin` (`"author_direct"` | `"cited_review"` | `"speculative"`). Never elevate cited prior work or hypotheses to direct experimental findings.
3. **Merge vs Non-Merge Audit**:
   - `merge_decisions[]`: Merge identical abstract terms/acronyms across papers ONLY as `scope: "cross_paper_concept"` with explicit provenance.
   - `non_merge_conflicts[]`: Keep distinct physical samples, model instances, datasets, experimental conditions, and homonymous abbreviations strictly separate per `source_id`. Never combine quantitative results across two studies into one conclusion.

---

## Step 3 — Build Graph, Execute Multi-Hop Queries & Write `/app/output/result.json` (构建图谱并执行多跳查询)

Run the 1-call multi-doc KG builder and Cypher/JSON multi-hop query engine:

```bash
python3 -B /skills/weekly-skill/scripts/build_and_query_kg.py \
  --corpus-json /app/work/corpus_index.json \
  --out-dir /app/output
```
*(Pass `--draft /app/work/kg_draft.json` if you created a curated draft; omit `--draft` to generate the full baseline + multi-hop queries automatically.)*

Verify `/app/output/result.json` (and `/app/output/knowledge_graph.{json,cypher}`):
- `result.documents`, `result.nodes`, `result.edges`, `result.merge_decisions`, `result.non_merge_conflicts`, and `result.queries` (`>= 3` executed queries with `query_id`, `cypher_pattern`, `query_text`, `subgraph_node_ids`, `subgraph_edge_ids`, `answer_summary`, `evidence_refs`, `unconfirmed_or_missing`).
- `claims[]` & `evidence[]` anchored to exact `source_id` + `paragraph_id` + `verbatim_excerpt`.
- `uncertainties[]` recording pagination boundaries (`paragraph_id` without PDF pages), linearized inline formulas, and absent figures/supplements.

---

## Step 4 — Run Zero-Deadlock Validation (运行防死锁验收)

```bash
python3 -B /skills/weekly-skill/scripts/validate_kg_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

| Exit / Output | Meaning | Action |
| --- | --- | --- |
| `exit 1` | Missing/invalid `/app/output/result.json`, empty deliverable, wrong `case_id`, or unreplaced placeholders (`TODO`/`TBD`/`placeholder`) | Fix the fatal error immediately and re-run once |
| `exit 0` + `warnings` | Advisory checks (metadata bleed, fabricated PDF page, excerpt match, `non_merge_conflicts`, `>=3` queries) | Inspect warnings once; fix real issues and finish cleanly |

### Edge-Case & Failure-Mode Playbook (常见失败模式与边界处理)
- **No `case.json` Mode**: Scripts auto-discover corpus files in `/input`, `/app/input`, `./input`, or `cwd` cleanly.
- **Same-Paper Multi-Format Deduplication**: `secondary-material.json` and `secondary-publisher.xml` map to one `source_id` rather than fake cross-paper evidence.
- **Unconfirmed / Missing Relations**: State unconfirmed edges explicitly in query `unconfirmed_or_missing` instead of guessing from co-occurrence.
- **Homonymous Acronyms & Distinct Studies**: Keep identical acronyms with different expansions (e.g., `SC`) and distinct samples/datasets in `non_merge_conflicts[]` rather than merging quantitative findings.
- **Deliverables Summary**: Always verify `/app/output/result.json`, `/app/output/knowledge_graph.json`, and `/app/output/knowledge_graph.cypher` exist and are non-empty.

### Controlled Scope & Assertion Origin Reference
| Field | Allowed Values | Purpose |
| --- | --- | --- |
| `scope` | `paper_scoped_instance`, `cross_paper_concept` | Prevents conflating study-specific samples/metrics across papers |
| `assertion_origin` | `author_direct`, `cited_review`, `speculative` | Separates direct findings from prior work or hypotheses |
| `relation_type` | `USES`, `EVALUATED_ON`, `MEASURED_BY`, `OUTPERFORMS`, `COMPARES_WITH`, `SUPPORTS`, `CONTRADICTS`, `PART_OF` | Directional typed edges with condition & provenance |
| `status` | `answered`, `partial`, `insufficient_evidence`, `input_error` | Honest deliverable status aligned to live `output_contract` |

### Multi-Hop & Cypher Query Outputs
- `/app/output/knowledge_graph.json`: Full queryable JSON bundle (`documents`, `nodes`, `edges`, `merge_decisions`, `non_merge_conflicts`, `queries`).
- `/app/output/knowledge_graph.cypher`: Ready-to-load `CREATE`/`MATCH` statements preserving `node_id`, `scope`, and `source_id`.

For relation taxonomy and alignment rules, see [relation-and-alignment-rules.md](references/relation-and-alignment-rules.md) and [kg-schema.json](references/kg-schema.json).
