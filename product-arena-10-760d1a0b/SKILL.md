---
name: literature-kg-builder
version: 1.0.0
description: >-
  Evidence-bound multi-paper scientific literature knowledge graph skill
  (product-arena-10-760d1a0b, Reading 15). Extracts paper-scoped entities and
  directed relations with paragraph-level provenance, performs cross-paper
  canonicalization vs non-merge conflict auditing, executes >=3 verifiable
  graph queries, and preserves missing/unconfirmed boundaries without conflating
  separate studies or fabricating PDF page numbers.
---

# Literature Knowledge Graph Builder (Reading 15)

Follow this 5-step protocol for every case (`/input/case.json`, `task.md`, and supplied corpus/paper files). Work under `/app/work`, deliver final outputs under `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never merge distinct studies or fabricate provenance.

---

## Step 1 — Inspect Corpus Manifest, Paper Boundaries & Contract

Run the zero-dependency corpus inspector first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_corpus.py \
  --input-dir /input \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md
```
Verify from `/app/work/corpus_index.json`:
- `case_id`, `output_contract`, and the exact task questions/query requirements from `task.md` and `case.json`.
- Independent documents (`documents[]`): check `corpus-manifest.json`, `material.json`, `primary-material.json`, `secondary-material.json`, `secondary-publisher.xml`, or PDF/text fallbacks.
- **Metadata isolation**: Root DOI/title/authors belong only to their bound `source_id` (Paper 1); never apply Paper 1 metadata to Paper 2. Multiple file formats of the same paper (e.g., JSON + XML of Paper 2) share one `source_id` and do NOT constitute cross-paper evidence.
- **Pagination boundary**: Check `has_pdf_pages`. When `false` (e.g., JATS XML/JSON paragraphs), use `paragraph_id` + `section` + `locator`; **never invent a synthetic `page: 1` and call it an original PDF page**.

---

## Step 2 — Extract Paper-Scoped Entities & Evidence-Bound Relations

Draft `/app/work/kg_draft.json` (or refine the builder output) following [relation-and-alignment-rules.md](references/relation-and-alignment-rules.md):
1. **Entities (`nodes[]`)**: Extract only entities explicitly named in the text (`Researcher`, `Material`, `Method`, `Task`, `Metric`, `Dataset`, `Sample`, `Condition`, `Claim`). Each node carries `node_id`, `canonical_name`, `entity_type`, `source_ids[]`, `aliases[]`, and at least one provenance anchor `{source_id, paragraph_id, section, verbatim_excerpt}`.
2. **Relations (`edges[]`)**: Use controlled types (`USES`, `APPLIES_TO`, `MEASURED_BY`, `COMPARES_WITH`, `OUTPERFORMS`, `SUPPORTS`, `CONTRADICTS`, `PART_OF`, `CAUSES_OR_ASSOCIATED_WITH`, `REPORTED_IN`). Specify `direction`, `conditions`, and `assertion_origin` (`author_direct` | `cited_review` | `speculative`) so prior-work citations or hypotheses are never promoted to direct experimental findings.
3. **Zero hallucination of omitted layers**: Do not infer pixel/image details, supplementary tables, or raw clinical/experimental numbers absent from the text.

---

## Step 3 — Cross-Paper Canonicalization & Anti-Conflation Audit

Resolve aliases, abbreviations (`Full Name (ABBR)`), and case variants across papers **only when identity is evidenced**:
- **Merge (`merge_decisions[]`)**: Record canonical concept merges with `merged_node_id`, `variants[]`, `source_ids[]`, `merge_basis`, and provenance excerpts.
- **Do NOT merge (`non_merge_conflicts[]`)**: Explicitly keep distinct physical samples, model instances, datasets, experimental conditions, and homonyms separate per paper even when they share a generic method or material term. Never synthesize conditions, sample sizes, or numerical metrics from two papers into one combined conclusion.

---

## Step 4 — Build Graph, Run >=3 Verifiable Queries & Assemble Output

Run the deterministic graph builder and query engine:
```bash
python3 -B /skills/weekly-skill/scripts/build_and_query_kg.py \
  --case-json /input/case.json \
  --corpus-json /app/work/corpus_index.json \
  --draft /app/work/kg_draft.json \
  --out-dir /app/output
```
Verify `/app/output/result.json` includes:
- `case_id` and all `output_contract` fields.
- `result.documents`, `result.nodes`, `result.edges`, `result.merge_decisions`, `result.non_merge_conflicts`, and `result.queries` (**at least 3 executed queries**, each with `query_id`, `query_text`, `subgraph_node_ids`, `subgraph_edge_ids`, `answer_summary`, `evidence_refs`, and `unconfirmed_or_missing`).
- `evidence[]` with verbatim excerpts and exact `source_id` + `paragraph_id` (plus `page` only if `has_pdf_pages` is `true`).
- Honest `status` (`"success"` | `"partial"` | `"cannot_determine"` | `"unreadable"` | `"failed"`), `status_reason`, and `uncertainties[]` covering unreported fields, linearized inline formulas, absent supplements/images, or source conflicts.

---

## Step 5 — Run Deterministic 12-Point Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_kg_output.py \
  --case-json /input/case.json \
  --corpus-json /app/work/corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (metadata bleed across papers, fabricated PDF page numbers, ungrounded `verbatim_excerpt`, `<3` executed queries, missing merge/non-merge records on multi-paper corpora, or placeholder text) until exit code `0`.
