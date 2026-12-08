---
name: citation-tracing-network-discovery
version: 1.1.0
description: >-
  Source-bound citation tracing, identity consolidation, and related-literature
  discovery skill (challenge-60a8202d). Traces direction-aware multi-hop backward and
  forward chains across JSON/JSONL/BibTeX/RIS/CSV/Crossref/EuropePMC payloads, merges
  preprint/conference/journal versions without homonym false merges, scores co-citation
  and bibliographic coupling (Jaccard/Cosine), detects self-citations, retracted nodes,
  broken DOIs, author-year mismatches, and missing hops, and isolates import states.
---

# Citation Tracing & Related-Work Discovery (`challenge-60a8202d`)

Follow this **5-step protocol** for `/input/case.json`, `/input/task.md`, and local payloads (Crossref, EuropePMC, BibTeX, RIS, JSONL, retained graphs, incremental imports, or PDFs). Work under `/app/work`, write final deliverables to `/app/output/result.json` (plus any `output_contract` paths; zero unrequested sidecars), and never fabricate live citations, global novelty, or unverified status.

---

## Step 1 — Inventory Seeds, Multi-Format Payloads & Import States

Run the zero-dependency direction-aware tracer first:
```bash
python3 -B /skills/weekly-skill/scripts/trace_citations.py \
  --input-dir /input \
  --out /app/work/citation_trace.json \
  --md-out /app/work/citation_report.md
```
Inspect `/app/work/citation_trace.json`:
- Verify `case_id`, `status`, `output_contract`, `graph_summary`, and `seed_count`.
- Keep `incremental_import_states[]` (organizer-local ingestions) separate from graph-traversed discoveries.

---

## Step 2 — Consolidate Identities & Audit Metadata Integrity

1. Merge preprint, conference, journal, and supplement versions into `canonical_nodes[]` via `version_of`, `doi`, `pmid`, `arxiv_id`, and `(norm_title, first_author_surname, year)` matching (`raw_node_count >= canonical_node_count`).
2. Enforce homonym & integrity guards:
   - Reject ID merges with `title_jaccard < 0.55` (`identifier_conflict`).
   - Flag malformed/placeholder DOIs (`broken_doi`), author/year conflicts (`author_year_mismatch`), and retracted/corrected items (`retracted_or_corrected: true`).

---

## Step 3 — Build Direction-Aware Graph, Similarity & Multi-Hop Paths

1. Record every edge in `citation_edges[]` with `source_node_id`, `target_node_id`, `edge_type` from [edge-taxonomy.json](references/edge-taxonomy.json) (`cites_backward`, `cited_by_forward`, `co_citation`, `bibliographic_coupling`, `shared_dataset_or_author`), `hop_distance`, `is_self_citation`, and `source_db` provenance.
2. **Never confuse direction**: `cites_backward` traces method/data origins; `cited_by_forward` traces later follow-ups/critiques; `co_citation` and `bibliographic_coupling` quantify parallel relatedness with `jaccard_similarity` and `cosine_similarity` over `shared_anchors[]`.
3. Explain multi-hop reachability in `citation_paths[]` (`seed_id`, `target_id`, `hops[]`) and assign `network_role` (`seed`, `foundational_origin`, `bridge_node`, `recent_followup`, `parallel_related`, `retracted_or_corrected`).

---

## Step 4 — Apply Stopping Rules, Status Honesty & Boundaries

1. Emit `status: "success"` when the local citation graph is clean and fully resolved—never over-trigger `"partial"` on solvable cases. Use `"partial"` (or `"cannot_determine"` if untraceable) when `uncertainties[]` logs retracted nodes, broken DOIs, mismatches, `missing_hop`, or missing preprint forward index.
2. Record `stopping_criteria`, `boundary_declaration` (`live_remote_coverage: "not_checked_offline"`, `global_novelty_claim: false`), and grounded `evidence[]`, then write `/app/output/result.json` matching [output-schema.json](references/output-schema.json).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --case-json /input/case.json \
  --trace-json /app/work/citation_trace.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (node conservation, invalid edge/role, dangling node ID, missing `source_db`, ungrounded `verbatim_excerpt`, false live/novelty claim, or placeholder text) until `exit 0`.

For graph traversal, similarity scoring, and merge rules, see [citation-tracing-playbook.md](references/citation-tracing-playbook.md).
