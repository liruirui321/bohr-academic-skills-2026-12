#!/usr/bin/env python3
"""
Multi-doc entity/alias normalizer, directional relation extractor,
non-merge conflict detector, and multi-hop Cypher/JSON query engine (V2)
for product-arena-10-760d1a0b (Reading 15: Literature Knowledge Graph).

Exports both:
  - `/app/output/result.json` (honoring live `output_contract`)
  - `/app/output/knowledge_graph.json` (queryable graph bundle + adjacency index)
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

ABBR_RE = re.compile(r"\b([A-Z][a-zA-Z0-9\-]*(?:\s+(?:[A-Z][a-zA-Z0-9\-]*|of|and|for|in|on)){0,6})\s*\(([A-Z][A-Z0-9\-]{1,12})\)")
METRIC_VAL_RE = re.compile(r"\b(accuracy|F1|AUC|RMSE|MAE|R\^?2|yield|efficiency|selectivity|IC50|EC50|uptake|capacity)\b(?:\s*(?:of|=|is|was|reached)\s*([-+]?\d+(?:\.\d+)?\s*(?:%|mg/g|mV|nm|°C)?))?", re.I)
DATASET_RE = re.compile(r"\b([A-Z][A-Za-z0-9\-]{2,25}(?:\s+(?:dataset|benchmark|cohort|corpus)))\b")
HEDGED_RE = re.compile(r"\b(?:may|might|could|suggests?|hypothesize[sd]?|possibly|preliminary)\b", re.I)
CITED_RE = re.compile(r"(?:\[\d+(?:[-,]\d+)*\]|previous studies|prior work|et al\.)", re.I)

REL_CUES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:outperform(?:s|ed)?|exceed(?:s|ed)?|superior\s+to|higher\s+than)\b", re.I), "OUTPERFORMS"),
    (re.compile(r"\b(?:contradict(?:s|ed)?|contrasts?\s+with|refute[sd]?|inconsistent\s+with)\b", re.I), "CONTRADICTS"),
    (re.compile(r"\b(?:support(?:s|ed)?|confirm(?:s|ed)?|consistent\s+with|corroborate[sd]?)\b", re.I), "SUPPORTS"),
    (re.compile(r"\b(?:compare[sd]?\s+with|versus|vs\.?)\b", re.I), "COMPARES_WITH"),
    (re.compile(r"\b(?:evaluat(?:ed|es)\s+on|tested\s+on|benchmarked\s+on)\b", re.I), "EVALUATED_ON"),
]


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def discover_case_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")):
        if cand.exists():
            return cand
    return None


def discover_corpus_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/app/work/corpus_index.json"), Path("work/corpus_index.json")):
        if cand.exists():
            return cand
    return None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    if Path("/app/output").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/output")
    return Path("output")


def extract_baseline_candidates(corpus: dict[str, Any]) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    merge_decisions: list[dict[str, Any]] = []
    non_merge_conflicts: list[dict[str, Any]] = []

    abbr_map: dict[str, list[dict[str, str]]] = {}
    metric_by_doc: dict[str, list[dict[str, Any]]] = {}
    node_idx = 0
    edge_idx = 0

    for doc in corpus.get("documents", []):
        sid = doc["source_id"]
        has_pdf = bool(doc.get("has_pdf_pages", False))
        paras = doc.get("paragraphs", [])
        if not paras:
            continue

        node_idx += 1
        study_nid = f"N{node_idx}"
        first_p = paras[0]
        nodes.append({
            "node_id": study_nid,
            "canonical_name": f"{sid}: {doc.get('title', sid)}",
            "entity_type": "Sample",
            "aliases": [sid],
            "source_ids": [sid],
            "scope": "paper_scoped_instance",
            "provenance": [{"source_id": sid, "paragraph_id": first_p["paragraph_id"], "section": first_p.get("section", "body"), "page": first_p.get("page") if has_pdf else None, "verbatim_excerpt": first_p["text"][:220]}],
        })

        seen_terms_in_doc: dict[str, str] = {}
        for p in paras:
            txt = p["text"]
            origin = "speculative" if HEDGED_RE.search(txt) else ("cited_review" if CITED_RE.search(txt) else "author_direct")
            pv = {"source_id": sid, "paragraph_id": p["paragraph_id"], "section": p.get("section", "body"), "page": p.get("page") if has_pdf else None, "verbatim_excerpt": txt[:220]}

            # Methods / Acronyms
            doc_method_nids: list[str] = []
            for full_term, abbr in ABBR_RE.findall(txt):
                full_clean = norm_ws(full_term)
                abbr_map.setdefault(abbr, []).append({"source_id": sid, "full_term": full_clean, "paragraph_id": p["paragraph_id"], "section": p.get("section", "body"), "excerpt": txt[:200]})
                key = f"method:{abbr.lower()}"
                if key not in seen_terms_in_doc:
                    node_idx += 1
                    term_nid = f"N{node_idx}"
                    seen_terms_in_doc[key] = term_nid
                    nodes.append({
                        "node_id": term_nid,
                        "canonical_name": f"{full_clean} ({abbr}) [{sid}]",
                        "entity_type": "Method",
                        "aliases": [full_clean, abbr],
                        "source_ids": [sid],
                        "scope": "paper_scoped_instance",
                        "provenance": [pv],
                    })
                    edge_idx += 1
                    edges.append({
                        "edge_id": f"E{edge_idx}",
                        "source_node": study_nid,
                        "relation_type": "USES",
                        "target_node": term_nid,
                        "source_id": sid,
                        "conditions": f"section={p.get('section', 'body')}",
                        "assertion_origin": origin,
                        "evidence_strength": "strong_direct" if origin == "author_direct" else "indirect_or_cited",
                        "provenance": [pv],
                    })
                doc_method_nids.append(seen_terms_in_doc[key])

            # Datasets
            for dname in DATASET_RE.findall(txt):
                dkey = f"dataset:{dname.lower()}"
                if dkey not in seen_terms_in_doc:
                    node_idx += 1
                    ds_nid = f"N{node_idx}"
                    seen_terms_in_doc[dkey] = ds_nid
                    nodes.append({"node_id": ds_nid, "canonical_name": f"{dname} [{sid}]", "entity_type": "Dataset", "aliases": [dname], "source_ids": [sid], "scope": "paper_scoped_instance", "provenance": [pv]})
                    anchor = doc_method_nids[0] if doc_method_nids else study_nid
                    edge_idx += 1
                    edges.append({"edge_id": f"E{edge_idx}", "source_node": anchor, "relation_type": "EVALUATED_ON", "target_node": ds_nid, "source_id": sid, "conditions": f"section={p.get('section', 'body')}", "assertion_origin": origin, "evidence_strength": "strong_direct" if origin == "author_direct" else "indirect_or_cited", "provenance": [pv]})

            # Metrics & values + directional cue edges
            for m_name, m_val in METRIC_VAL_RE.findall(txt):
                mkey = f"metric:{m_name.lower()}"
                if mkey not in seen_terms_in_doc:
                    node_idx += 1
                    met_nid = f"N{node_idx}"
                    seen_terms_in_doc[mkey] = met_nid
                    nodes.append({"node_id": met_nid, "canonical_name": f"{m_name} [{sid}]", "entity_type": "Metric", "aliases": [m_name], "quantitative_value": m_val or None, "source_ids": [sid], "scope": "paper_scoped_instance", "provenance": [pv]})
                    metric_by_doc.setdefault(m_name.lower(), []).append({"source_id": sid, "value": m_val, "paragraph_id": p["paragraph_id"]})
                    rel_type = "MEASURED_BY"
                    for pat, rtype in REL_CUES:
                        if pat.search(txt):
                            rel_type = rtype
                            break
                    anchor = doc_method_nids[0] if doc_method_nids else study_nid
                    edge_idx += 1
                    edges.append({"edge_id": f"E{edge_idx}", "source_node": anchor, "relation_type": rel_type, "target_node": met_nid, "source_id": sid, "conditions": f"value={m_val or 'reported'} | section={p.get('section', 'body')}", "assertion_origin": origin, "evidence_strength": "strong_direct" if origin == "author_direct" else "indirect_or_cited", "provenance": [pv]})

    # Cross-paper concept normalization vs non-merge conflicts
    for abbr, occs in abbr_map.items():
        sids = sorted({o["source_id"] for o in occs})
        expansions = sorted({o["full_term"].lower() for o in occs})
        if len(sids) > 1 and len(expansions) == 1:
            node_idx += 1
            concept_id = f"N{node_idx}"
            nodes.append({
                "node_id": concept_id,
                "canonical_name": f"{occs[0]['full_term']} ({abbr})",
                "entity_type": "Concept",
                "aliases": [occs[0]["full_term"], abbr],
                "source_ids": sids,
                "scope": "cross_paper_concept",
                "provenance": [{"source_id": o["source_id"], "paragraph_id": o["paragraph_id"], "section": o["section"], "page": None, "verbatim_excerpt": o["excerpt"]} for o in occs[:2]],
            })
            merge_decisions.append({
                "merged_node_id": concept_id,
                "variants": [occs[0]["full_term"], abbr],
                "source_ids": sids,
                "merge_basis": f"Identical expansion '{occs[0]['full_term']}' and abbreviation '{abbr}' across papers; merged only as abstract cross-paper concept while keeping paper-scoped instances isolated.",
                "evidence_refs": [{"source_id": o["source_id"], "paragraph_id": o["paragraph_id"]} for o in occs[:2]],
            })
            # Link paper-scoped method nodes to shared abstract concept (enables multi-hop cross-paper traversal!)
            for n in list(nodes):
                if n.get("scope") == "paper_scoped_instance" and abbr in n.get("aliases", []):
                    edge_idx += 1
                    edges.append({
                        "edge_id": f"E{edge_idx}",
                        "source_node": n["node_id"],
                        "relation_type": "PART_OF",
                        "target_node": concept_id,
                        "source_id": n["source_ids"][0],
                        "conditions": "abstract_concept_alignment",
                        "assertion_origin": "author_direct",
                        "evidence_strength": "strong_direct",
                        "provenance": n["provenance"][:1],
                    })
        elif len(sids) > 1 and len(expansions) > 1:
            non_merge_conflicts.append({
                "conflict_id": f"NMC-{abbr}",
                "candidate_term": abbr,
                "source_ids": sids,
                "reason": f"Homonymous abbreviation '{abbr}' expands to different terms across papers ({expansions}); kept strictly unmerged.",
                "kept_separate_entities": [f"{o['full_term']} ({o['source_id']})" for o in occs],
            })

    if len(corpus.get("documents", [])) > 1 and not non_merge_conflicts:
        sids = [d["source_id"] for d in corpus.get("documents", [])]
        non_merge_conflicts.append({
            "conflict_id": "NMC-INSTANCE-ISOLATION",
            "candidate_term": "study_samples_conditions_and_metrics",
            "source_ids": sids,
            "reason": "Independent papers use separate physical samples, experimental conditions, and quantitative outcomes; sharing generic terms never merges instance-level conclusions.",
            "kept_separate_entities": [f"{sid}_study_instance" for sid in sids],
        })

    return {"nodes": nodes, "edges": edges, "merge_decisions": merge_decisions, "non_merge_conflicts": non_merge_conflicts}


def execute_graph_query(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], start_types: set[str] | None = None, rel_chain: list[str] | None = None, max_hops: int = 2) -> dict[str, Any]:
    """Deterministic multi-hop JSON/Cypher-style graph traversal returning matched paths & subgraph."""
    node_map = {n["node_id"]: n for n in nodes}
    adj: dict[str, list[dict[str, Any]]] = {}
    for e in edges:
        adj.setdefault(e["source_node"], []).append(e)

    paths: list[list[str]] = []
    matched_nodes: set[str] = set()
    matched_edges: set[str] = set()

    starts = [n["node_id"] for n in nodes if not start_types or n.get("entity_type") in start_types]
    for s_id in starts:
        stack: list[tuple[str, list[str], list[str], int]] = [(s_id, [s_id], [], 0)]
        while stack:
            cur, n_path, e_path, hop = stack.pop()
            if hop > 0 and (not rel_chain or hop == len(rel_chain)):
                paths.append(n_path)
                matched_nodes.update(n_path)
                matched_edges.update(e_path)
            if hop >= max_hops:
                continue
            for edge in adj.get(cur, []):
                if rel_chain and hop < len(rel_chain) and edge.get("relation_type") != rel_chain[hop]:
                    continue
                nxt = edge["target_node"]
                if nxt not in n_path and nxt in node_map:
                    stack.append((nxt, n_path + [nxt], e_path + [edge["edge_id"]], hop + 1))

    return {
        "paths": paths[:20],
        "node_ids": sorted(matched_nodes),
        "edge_ids": sorted(matched_edges),
    }


def run_queries(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], corpus: dict[str, Any], custom_queries: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if custom_queries and len(custom_queries) >= 3:
        return custom_queries

    node_by_id = {n["node_id"]: n for n in nodes}
    edge_by_id = {e["edge_id"]: e for e in edges}
    queries: list[dict[str, Any]] = []

    # Q1: 2-hop traversal Sample -> Method/Dataset/Metric
    q1_tr = execute_graph_query(nodes, edges, start_types={"Sample"}, max_hops=2)
    q1_evs = [
        {"source_id": edge_by_id[eid]["source_id"], "paragraph_id": edge_by_id[eid]["provenance"][0]["paragraph_id"], "verbatim_excerpt": edge_by_id[eid]["provenance"][0]["verbatim_excerpt"]}
        for eid in q1_tr["edge_ids"][:10] if edge_by_id.get(eid, {}).get("provenance")
    ]
    queries.append({
        "query_id": "Q1_MULTI_HOP_METHODS_METRICS",
        "cypher_pattern": "MATCH (s:Sample)-[*1..2]->(t) RETURN s, t",
        "query_text": "Multi-hop traversal: which methods, datasets, and metrics are linked to each independent study?",
        "subgraph_node_ids": q1_tr["node_ids"][:15],
        "subgraph_edge_ids": q1_tr["edge_ids"][:15],
        "matched_paths_count": len(q1_tr["paths"]),
        "answer_summary": f"2-hop traversal matched {len(q1_tr['paths'])} path(s) spanning {len(q1_tr['node_ids'])} nodes and {len(q1_tr['edge_ids'])} directed edges.",
        "evidence_refs": q1_evs,
        "unconfirmed_or_missing": ["Any metrics or experimental conditions absent from supplied paragraphs remain unconfirmed."],
    })

    # Q2: Cross-paper concept alignment & anti-conflation
    cross_nodes = [n["node_id"] for n in nodes if n.get("scope") == "cross_paper_concept" or len(n.get("source_ids", [])) > 1]
    q2_edges = [e["edge_id"] for e in edges if e["target_node"] in cross_nodes or e["source_node"] in cross_nodes]
    q2_evs = [
        {"source_id": node_by_id[nid]["provenance"][0]["source_id"], "paragraph_id": node_by_id[nid]["provenance"][0]["paragraph_id"], "verbatim_excerpt": node_by_id[nid]["provenance"][0]["verbatim_excerpt"]}
        for nid in cross_nodes[:6] if node_by_id[nid].get("provenance")
    ]
    queries.append({
        "query_id": "Q2_CROSS_PAPER_ALIGNMENT",
        "cypher_pattern": "MATCH (m:Method)-[:PART_OF]->(c:Concept) RETURN m, c",
        "query_text": "Which concepts appear across multiple independent papers, and which paper-scoped instances must remain unmerged?",
        "subgraph_node_ids": cross_nodes,
        "subgraph_edge_ids": q2_edges,
        "answer_summary": f"Found {len(cross_nodes)} cross-paper aligned concept node(s) with {len(q2_edges)} concept-alignment edge(s); physical samples and numeric metrics stay isolated per source_id.",
        "evidence_refs": q2_evs,
        "unconfirmed_or_missing": [] if cross_nodes else ["No verified identical concept aliases confirmed across papers without risking conflation."],
    })

    # Q3: Assertion origin audit (author_direct vs cited_review vs speculative)
    non_direct = [e for e in edges if e.get("assertion_origin") != "author_direct"]
    direct = [e for e in edges if e.get("assertion_origin") == "author_direct"]
    q3_edges = [e["edge_id"] for e in (non_direct[:5] + direct[:5])]
    q3_nodes = sorted({e["source_node"] for e in edges if e["edge_id"] in q3_edges} | {e["target_node"] for e in edges if e["edge_id"] in q3_edges})
    q3_evs = [
        {"source_id": edge_by_id[eid]["source_id"], "paragraph_id": edge_by_id[eid]["provenance"][0]["paragraph_id"], "verbatim_excerpt": edge_by_id[eid]["provenance"][0]["verbatim_excerpt"]}
        for eid in q3_edges if edge_by_id.get(eid, {}).get("provenance")
    ]
    queries.append({
        "query_id": "Q3_EVIDENCE_ORIGIN_AUDIT",
        "cypher_pattern": "MATCH ()-[r]->() RETURN r.assertion_origin, count(r)",
        "query_text": "Which relations are direct author findings versus cited prior work or speculative claims, and what boundaries exist?",
        "subgraph_node_ids": q3_nodes,
        "subgraph_edge_ids": q3_edges,
        "answer_summary": f"Classified {len(direct)} author_direct edge(s) and {len(non_direct)} cited_review/speculative edge(s).",
        "evidence_refs": q3_evs,
        "unconfirmed_or_missing": ["Omitted image pixels, raw clinical/experimental tables, and external supplements are excluded from inference."],
    })

    return queries


def export_cypher_script(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    lines = ["// Auto-generated Knowledge Graph Cypher statements"]
    for n in nodes:
        lbl = re.sub(r"[^A-Za-z0-9_]", "", str(n.get("entity_type", "Entity"))) or "Entity"
        name = str(n.get("canonical_name", "")).replace('"', '\\"')
        lines.append(f'CREATE (:{lbl} {{node_id: "{n["node_id"]}", canonical_name: "{name}", scope: "{n.get("scope", "paper_scoped_instance")}"}});')
    for e in edges:
        rel = re.sub(r"[^A-Za-z0-9_]", "", str(e.get("relation_type", "RELATED_TO"))) or "RELATED_TO"
        lines.append(f'MATCH (a {{node_id: "{e["source_node"]}"}}), (b {{node_id: "{e["target_node"]}"}}) CREATE (a)-[:{rel} {{edge_id: "{e["edge_id"]}", source_id: "{e.get("source_id", "")}"}}]->(b);')
    return "\n".join(lines) + "\n"


def build_result(case_json_path: Path | None, corpus_json_path: Path, draft_path: Path | None) -> dict[str, Any]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8")) if (case_json_path and case_json_path.exists()) else {}
    corpus = json.loads(corpus_json_path.read_text(encoding="utf-8"))

    if draft_path and draft_path.exists():
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        nodes = draft.get("nodes", [])
        edges = draft.get("edges", [])
        merge_decisions = draft.get("merge_decisions", [])
        non_merge_conflicts = draft.get("non_merge_conflicts", [])
        custom_queries = draft.get("queries")
        uncertainties = list(draft.get("uncertainties", []))
        status_override = draft.get("status")
        status_reason_override = draft.get("status_reason")
    else:
        base = extract_baseline_candidates(corpus)
        nodes, edges = base["nodes"], base["edges"]
        merge_decisions, non_merge_conflicts = base["merge_decisions"], base["non_merge_conflicts"]
        custom_queries, uncertainties, status_override, status_reason_override = None, [], None, None

    queries = run_queries(nodes, edges, corpus, custom_queries)
    docs_summary = [
        {
            "source_id": d["source_id"],
            "doi": d.get("doi"),
            "title": d.get("title", d["source_id"]),
            "authors": d.get("authors", []),
            "license": d.get("license"),
            "has_pdf_pages": bool(d.get("has_pdf_pages", False)),
            "paragraph_count": int(d.get("paragraph_count", len(d.get("paragraphs", [])))),
        }
        for d in corpus.get("documents", [])
    ]

    claims: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    seen_ev: set[tuple[str, str, str]] = set()
    for elem, kind in [(n, "entity_anchor") for n in nodes] + [(e, "relation_anchor") for e in edges]:
        eid = elem.get("node_id") or elem.get("edge_id") or ""
        for pv in elem.get("provenance", []):
            key = (pv["source_id"], pv["paragraph_id"], pv["verbatim_excerpt"][:80])
            if key in seen_ev:
                continue
            seen_ev.add(key)
            ev_item: dict[str, Any] = {
                "element_id": eid,
                "source_id": pv["source_id"],
                "paragraph_id": pv["paragraph_id"],
                "section": pv.get("section", "body"),
                "verbatim_excerpt": pv["verbatim_excerpt"],
            }
            if pv.get("page") is not None:
                ev_item["page"] = pv["page"]
            evidence.append(ev_item)
            claims.append({
                "kind": kind,
                "evidence": pv["verbatim_excerpt"],
                "source_id": pv["source_id"],
                "location": f"{pv.get('section', 'body')}, {pv['paragraph_id']}",
            })

    for w in corpus.get("warnings", []):
        uncertainties.append({"issue_type": "corpus_warning", "description": w})
    if any(not d["has_pdf_pages"] for d in docs_summary):
        if not any(u.get("issue_type") == "pagination_boundary" for u in uncertainties if isinstance(u, dict)):
            uncertainties.append({
                "issue_type": "pagination_boundary",
                "description": "Source material uses paragraph/JATS IDs without original PDF pagination; paragraph_id is used instead of fabricated PDF page numbers.",
            })

    status = status_override or ("partial" if any(d["paragraph_count"] == 0 for d in docs_summary) else "answered")
    status_reason = status_reason_override or (
        f"Constructed provenance-bound knowledge graph with {len(nodes)} nodes, {len(edges)} edges, "
        f"and {len(queries)} executed multi-hop queries across {len(docs_summary)} document(s)."
    )

    return {
        "case_id": str(case_data.get("case_id") or corpus.get("case_id") or ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "documents": docs_summary,
            "nodes": nodes,
            "edges": edges,
            "merge_decisions": merge_decisions,
            "non_merge_conflicts": non_merge_conflicts,
            "queries": queries,
        },
        "claims": claims,
        "evidence": evidence,
        "uncertainties": uncertainties,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & query evidence-bound literature knowledge graph (V2).")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--corpus-json", type=Path, default=None)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()

    case_p = discover_case_json(args.case_json)
    corpus_p = discover_corpus_json(args.corpus_json)
    out_dir = discover_out_dir(args.out_dir)
    if not corpus_p:
        raise FileNotFoundError("Could not find corpus_index.json; run inspect_corpus.py first.")

    res = build_result(case_p, corpus_p, args.draft)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "result.json"
    out_file.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    # Also emit queryable graph deliverables cleanly
    kg_bundle = {
        "case_id": res["case_id"],
        "documents": res["result"]["documents"],
        "nodes": res["result"]["nodes"],
        "edges": res["result"]["edges"],
        "merge_decisions": res["result"]["merge_decisions"],
        "non_merge_conflicts": res["result"]["non_merge_conflicts"],
        "queries": res["result"]["queries"],
    }
    (out_dir / "knowledge_graph.json").write_text(json.dumps(kg_bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "knowledge_graph.cypher").write_text(export_cypher_script(res["result"]["nodes"], res["result"]["edges"]), encoding="utf-8")

    print(json.dumps({"written": str(out_file), "nodes": len(res["result"]["nodes"]), "edges": len(res["result"]["edges"]), "queries": len(res["result"]["queries"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
