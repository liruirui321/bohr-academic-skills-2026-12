---
name: citation-tracing-network-discovery
version: 1.0.0
description: >-
  Source-bound citation tracing, identity consolidation, and related-literature
  discovery skill (challenge-60a8202d). Traces direction-aware backward references and
  forward citations across multi-hop graphs from seed papers, merges preprint/conference/
  journal/supplement versions without homonym false merges, computes co-citation and
  bibliographic-coupling links, explains hop-by-hop citation paths with source provenance,
  isolates organizer-local incremental import states, and prevents fabricated live coverage
  or unverified citation/status claims.
---

# Citation Tracing & Related-Work Discovery (`challenge-60a8202d`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied seed papers, Crossref/EuropePMC/publisher payloads, retained reference graphs, incremental import states, or PDFs). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate live citations, global novelty, or unverified full-text status.

---

## Step 1 — Inventory Seeds, Reference Graphs & Import States

Run the zero-dependency citation graph builder and tracer first:
```bash
python3 -B /skills/weekly-skill/scripts/trace_citations.py \
  --input-dir /input \
  --out /app/work/citation_trace.json \
  --md-out /app/work/citation_report.md
```
Confirm from `/app/work/citation_trace.json`:
- `case_id`, `output_contract`, `seed_paper_ids[]`, and all local documents, Crossref/EuropePMC/publisher responses, and retained reference graphs.
- Separate `incremental_import_states[]` (organizer-local ingestions) from graph-traversed discoveries.

---

## Step 2 — Consolidate Paper Identities & Version Variants

1. Merge preprint, conference, journal, and supplement versions of the same work into `canonical_nodes[]` using `doi`, `pmid`, `pmcid`, `arxiv_id`, and `(norm_title, first_author_surname, year)` matching.
2. Gate ID matches with `title_sim >= 0.55` to block homonym or identifier-collision false merges; flag retracted/corrected nodes (`retracted_or_corrected: true`).
3. Record explicit `merged_versions[]` evidence and preserve `raw_node_count >= canonical_node_count`.

---

## Step 3 — Build Direction-Aware Graph & Explain Multi-Hop Paths

1. Represent every edge in `citation_edges[]` with explicit `source_node_id`, `target_node_id`, `edge_type` from [edge-taxonomy.json](references/edge-taxonomy.json) (`cites_backward`, `cited_by_forward`, `co_citation`, `bibliographic_coupling`, `shared_dataset_or_author`), `hop_distance` from nearest seed, and `source_db` provenance.
2. **Never confuse direction**:
   - Backward (`cites_backward`): seed or node references an earlier method/dataset origin.
   - Forward (`cited_by_forward`): later work cites the seed/node.
   - Parallel (`co_citation`, `bibliographic_coupling`): indirect similarity anchored on shared references/citers.
3. Explain multi-hop connections in `citation_paths[]` (`seed_id`, `target_id`, `hops[]` with per-hop direction and source basis) and classify `network_role` (`seed`, `foundational_origin`, `bridge_node`, `recent_followup`, `parallel_related`).

---

## Step 4 — Apply Pruning, Stopping Rules & Honest Boundaries

1. Record explicit `stopping_criteria` (hop limit reached, zero new canonical nodes in expansion wave, missing forward-citation index on recent preprints, or rate-limited/offline local boundary).
2. Enforce strict boundaries: `live_remote_coverage: "not_checked_offline"`, `global_novelty_claim: false`, and log missing citation links, retracted items, or version conflicts in `uncertainties[]`.
3. Write `/app/output/result.json` matching [output-schema.json](references/output-schema.json).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --case-json /input/case.json \
  --trace-json /app/work/citation_trace.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (node conservation error, invalid edge direction, dangling edge/path node ID, missing source provenance on edge, ungrounded `verbatim_excerpt`, false live/novelty claim, or placeholder text) until exit code `0`.

For graph traversal, co-citation scoring, and version-merge rules, read [citation-tracing-playbook.md](references/citation-tracing-playbook.md).
