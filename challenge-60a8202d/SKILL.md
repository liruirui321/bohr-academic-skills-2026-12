---
name: citation-tracing-network-discovery
version: 2.0.0
description: >-
  Bilingual (CN+EN) source-bound citation tracing and related-work discovery skill
  (challenge-60a8202d). Auto-discovers seeds, Crossref/EuropePMC/publisher payloads,
  retained reference graphs, PDFs, and incremental import states; builds a bidirectional
  citation graph with hop-by-hop paths and bridge-paper rankings; consolidates preprint/
  conference/journal versions with homonym guards; isolates local imports; and dynamically
  honors output_contract into /app/output/result.json without validator deadlocks.
---

# Citation Tracing & Related-Work Discovery / 引文追踪与关联文献发现 (`challenge-60a8202d`)

Trace forward citations, backward references, co-citation/bibliographic-coupling links, and multi-hop paths from seed papers across local snapshots and retained reference graphs. Work under `/app/work`, deliver `/app/output/result.json` (with `case_id` and every `output_contract` field), and **never** fabricate live citations, global novelty, or unverified full-text status.

> **Four Core Guarantees / 四大核心准则**
> 1. **方向严明 (Direction-Aware Bidirectional Graph)**: Strictly distinguish backward references (`cites_backward`: seed/node cites an earlier origin) from forward citations (`cited_by_forward`: later work cites seed/node) and parallel similarity (`co_citation`, `bibliographic_coupling`).
> 2. **身份归并防同名误并 (Version Consolidation & Homonym Guard)**: Merge preprint, conference, journal, and supplement versions into `canonical_nodes[]` via `DOI`/`PMID`/`arXiv`/title+author+year, gated by `title_sim >= 0.55` to block ID collisions; flag retracted/corrected nodes (`retracted_or_corrected: true`).
> 3. **桥接节点与多跳路径可解释 (Bridge-Paper Ranking & Hop Paths)**: Rank key bridge/foundational/followup papers (`bridge_paper_rankings[]`) by path participation, bidirectional degree, and co-citation/coupling strength, and emit hop-by-hop `citation_paths[]` with per-hop `source_db`.
> 4. **离线边界与导入隔离 (Offline Boundary & Import Isolation)**: Isolate `incremental_import_states` from active graph expansion; enforce `live_remote_coverage: "not_checked_offline"` and `global_novelty_claim: false`.

---

## Fast 4-Step Execution Workflow / 四步高效工作流

### Step 1 — Build Bidirectional Graph, Consolidate Versions & Rank Bridge Papers (`< 1s`)
Run the auto-discovering tracer (checks `/input`, `/app/input`, `./input`, or `cwd`, and tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/trace_citations.py \
  --out /app/work/citation_trace.json \
  --md-out /app/work/citation_report.md
```
Inspect `/app/work/citation_trace.json`:
- `graph_summary`: `seed_count`, `raw_node_count`, `canonical_node_count` (`<= raw_node_count`), `edge_count`.
- `canonical_nodes[]`: consolidated works with `merged_versions[]`, `hop_distance`, `network_role`, and `retracted_or_corrected`.
- `citation_edges[]` & `citation_paths[]`: directed edges and hop-by-hop explanations from seeds.
- `bridge_paper_rankings[]`: ranked works by `bridge_score`, `in_degree_forward`, `out_degree_backward`, `co_citation_links`, and `bibliographic_coupling_links`.

---

### Step 2 — Audit Retractions, Homonym Collisions & Stopping Criteria
Consult [citation-tracing-playbook.md](references/citation-tracing-playbook.md) and [edge-taxonomy.json](references/edge-taxonomy.json). Optionally write `/app/work/citation_notes.json` to attach additional verbatim `evidence[]` or `uncertainties[]`:

| Anomaly / 异常情形 | Required Action / 规范处置 | Forbidden / 严格禁止 |
| --- | --- | --- |
| **ID collision / homonym** | Keep nodes separate; log `identifier_conflict` in `uncertainties[]` | Merging unrelated papers sharing a typo ID |
| **Retracted / corrected paper** | Set `retracted_or_corrected: true` & log in `uncertainties[]`, set `status="partial"` | Hiding retraction status or treating as valid endorsement |
| **Recent preprint with 0 forward citations** | Record `missing_forward_index` in `stopping_criteria` / `uncertainties[]` | Inventing forward citations |
| **Offline local snapshot** | Keep `live_remote_coverage: "not_checked_offline"`, `global_novelty_claim: false` | Claiming `"100% latest citations"` or `"guaranteed global novelty"` |

---

### Step 3 — Assemble `/app/output/result.json` & Report (`< 1s`)
Run the builder to emit `/app/output/result.json`, `/app/output/citation_report.md`, and dynamically populate **every** field/path in `case.json`'s `output_contract`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_citation_output.py \
  --out-dir /app/output
```
Verify `/app/output/result.json` contains `case_id`, `status`, `status_reason`, `result` (`graph_summary`, `canonical_nodes`, `citation_edges`, `citation_paths`, `bridge_paper_rankings`, `related_work_signals`, `stopping_criteria`, `boundary_declaration`), `evidence[]`, and `uncertainties[]`.

---

### Step 4 — Run Non-Deadlocking Diagnostic Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- `critical_errors` (causes `exit 1`): missing/invalid `/app/output/result.json`, empty deliverable/`result`, `case_id` mismatch, missing required `output_contract` path file, or `TODO`/`TBD`/`FIXME` placeholders. Fix immediately if non-empty.
- `warnings` (advisory only, `exit 0`): node conservation error, invalid `network_role`/`edge_type`, dangling edge node, `global_novelty_claim=True`, ungrounded `verbatim_excerpt`, or `status="success"` hiding retracted nodes. Review once without looping.

---

## Network Roles, Edge Taxonomy & Status Machine / 角色、边类型与状态机

- **Allowed `network_role`**: `seed`, `foundational_origin`, `bridge_node`, `recent_followup`, `parallel_related`, `retracted_or_corrected`.
- **Allowed `edge_type`**: `cites_backward`, `cited_by_forward`, `co_citation`, `bibliographic_coupling`, `shared_dataset_or_author`.
- **Bridge Score Formula**: `path_participation * 2.0 + min(in_degree, out_degree) * 1.5 + 0.5 * (co_citation + bib_coupling)`.
- **Version Consolidation Order**: `explicit_version_of` -> `exact_doi` -> `exact_pmid` -> `exact_arxiv_id` -> `title_jaccard >= 0.86` + author surname + `|year_diff| <= 2` (with `title_sim >= 0.55` homonym guard on ID collisions).
- **Stopping Criteria**: Record explicit `stopping_criteria` (`max_hops` reached, local retained graph exhausted, or missing forward-citation index).
- **Zero Deadlock**: `validate_citation_output.py` exits `0` whenever `critical_errors` is empty, reporting domain/graph diagnostics in `warnings`.
- **Incremental Import Isolation**: Keep `incremental_import_states` separate from active graph traversal hits.

| `status` | Condition | Action |
| --- | --- | --- |
| `success` | Seed graph traced cleanly, zero retracted/collision anomalies | Emit complete `/app/output/result.json` + report |
| `partial` | Retracted/corrected node, ID collision, or missing forward-citation coverage | Deliver grounded graph honestly; set `status="partial"` and log in `uncertainties[]` |
| `cannot_determine` | No seed paper, reference graph, or citation payload supplied | Do NOT invent citations; report missing inputs |
| `failed` | Input files corrupted/unreadable | Report exact file and error |

- **Output Paths**: `/app/output/result.json` + `/app/output/citation_report.md` (and any custom path in `output_contract`).
- **Dynamic Contract**: `build_citation_output.py` automatically preserves `case_id` and populates every field listed in `output_contract`.
- **Path Explanation**: Every entry in `citation_paths[]` records `seed_id`, `target_id`, `hop_count`, and hop-by-hop `{from, to, edge_type, source_db}` so third parties can audit indirect reachability vs. direct citation.
- **Boundary Enforcement**: Always output `boundary_declaration: {"mode": "local_source_bound", "live_remote_coverage": "not_checked_offline", "global_novelty_claim": false}`.
- **Fallback Seed Selection**: If no explicit `seed_ids` appear in `case.json`, the tracer deterministically selects the highest-degree node as primary seed and notes the choice in `citation_trace.json`.
- **Node Conservation**: Always verify `raw_node_count >= canonical_node_count` and keep `merged_versions[]` audit logs intact.
- **Evidence Grounding**: Anchor `evidence[]` `verbatim_excerpt` strings directly to observed local payload titles, abstracts, or PDF previews.
- **No Unverified Citations**: Never invent forward citers, DOIs, or retracted-status overrides not present in `/input`.
- **References**: [citation-tracing-playbook.md](references/citation-tracing-playbook.md) | [edge-taxonomy.json](references/edge-taxonomy.json) | [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
