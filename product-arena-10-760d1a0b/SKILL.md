---
name: literature-kg-builder
version: 2.0.0
description: >-
  Evidence-bound multi-paper literature knowledge graph skill (product-arena-10-760d1a0b,
  Reading 15). Normalizes entity aliases (PD-1/PD1), extracts directed typed relations with
  sentence-level negation/polarity & conditions, audits conflicts/topology/non-merge boundaries,
  executes >=3 verifiable queries, and honors dynamic output_contract fields.
---

# Literature Knowledge Graph Builder (`product-arena-10-760d1a0b`)

Build a provenance-bound multi-paper KG under `/app/work`, delivering `/app/output/result.json` with `case_id` and all `output_contract` fields (zero unrequested sidecars). Clean solvable inputs MUST emit `status: "success"`.

---

## Step 1 — Inspect Corpus, Metadata Isolation & Pagination

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_corpus.py \
  --input-dir /input --out /app/work/corpus_index.json --md-out /app/work/corpus_index.md
```

- **Metadata isolation**: Root `doi`/`title`/`authors` belong strictly to Paper 1; never apply to Paper 2. Same-paper multi-format files (`secondary-material.json` + `secondary-publisher.xml`) share one `source_id`.
- **Pagination boundary**: When `has_pdf_pages` is `false` (JATS/JSON/MD), use `paragraph_id` + `section` and `page: null`; never invent synthetic `page: 1`. Flag encrypted PDFs as `unreadable` and OCR pages as `partial`.

---

## Step 2 — Extract Entities, Relations, Polarity & Conflicts

Draft `/app/work/kg_draft.json` or refine builder output per [relation-and-alignment-rules.md](references/relation-and-alignment-rules.md) and [kg-schema.json](references/kg-schema.json):
- **Normalization & Canonicalization**: Fold case, hyphens, and plurals (`PD-1` / `PD1` / `Programmed cell death 1`) so variants do not spawn duplicate nodes. Merge verified abstract concepts in `merge_decisions[]` and link paper instances via `PART_OF` (zero orphan concepts).
- **Non-Merge Conflicts (`non_merge_conflicts[]`)**: Keep distinct physical samples, cohorts, datasets, experimental conditions, and homonym acronyms (`CC`) strictly isolated per `source_id`.
- **Directed Relations & Polarity**: Extract controlled types (`USES`, `APPLIES_TO`, `MEASURED_BY`, `COMPARES_WITH`, `OUTPERFORMS`, `SUPPORTS`, `CONTRADICTS`, `PART_OF`, `CAUSES_OR_ASSOCIATED_WITH`, `REPORTED_IN`) with `polarity` (`positive` | `negative` | `uncertain`), `negated`, `negation_cue` (`does not inhibit` vs `inhibits`), `conditions`, and `assertion_origin` (`author_direct` | `cited_review` | `speculative`).
- **Conflict & Uncertainty Edges**: Emit `CONTRADICTS` edges for opposing-polarity claims; never fabricate omitted image pixels or supplementary numbers.

---

## Step 3 — Build KG, Audit Topology & Run >=3 Queries

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_and_query_kg.py \
  --case-json /input/case.json --corpus-json /app/work/corpus_index.json \
  --out-dir /app/output
```

Verify `/app/output/result.json` contains:
- `result.documents`, `result.nodes`, `result.edges`, `result.merge_decisions`, `result.non_merge_conflicts`, and `result.graph_audit` (`connected_components_count`, `orphan_nodes`, `self_loops`, `inverse_duplicate_edges`, `polarity_conflicts`).
- `result.queries` (**>=3 executed queries** with `subgraph_node_ids`, `subgraph_edge_ids`, `answer_summary`, `evidence_refs`, `unconfirmed_or_missing`).
- Top-level `evidence[]` (verbatim excerpts) and `uncertainties[]` (pagination boundary, encrypted PDFs, missing supplements).

---

## Step 4 — Validate Non-Blockingly & Confirm Clean Output

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_kg_output.py \
  --case-json /input/case.json --corpus-json /app/work/corpus_index.json \
  --out-dir /app/output --out /app/work/validation_report.json
```

Resolve any `errors` (exit 1: `case_id` mismatch, DOI/title bleed, fabricated PDF `page`, ungrounded `verbatim_excerpt`, `<3` queries, placeholders) and review advisory `warnings` (orphans, self-loops, duplicate edges, polarity mismatches) before finishing.

| Status | Trigger Condition |
| --- | --- |
| `success` | All input documents cleanly parsed and validated |
| `partial` | OCR-required pages, partial empty source, or unresolved gaps |
| `unreadable` | Encrypted PDF or zero extractable text across all sources |
