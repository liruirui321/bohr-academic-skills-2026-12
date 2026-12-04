#!/usr/bin/env python3
"""
Deterministic Knowledge Graph builder, cross-paper canonicalization/non-merge auditor,
and >=3-query execution engine for product-arena-10-760d1a0b (Reading 15).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ABBR_RE = re.compile(r"\b([A-Z][a-zA-Z0-9\-]*(?:\s+(?:[A-Z][a-zA-Z0-9\-]*|of|and|for|in|on)){0,6})\s*\(([A-Z][A-Z0-9\-]{1,12})\)")
METRIC_RE = re.compile(r"\b(?:accuracy|F1|AUC|RMSE|MAE|R\^?2|yield|efficiency|selectivity|IC50|EC50|p-value)\b", re.I)
HEDGED_RE = re.compile(r"\b(?:may|might|could|suggests?|hypothesize[sd]?|possibly|preliminary)\b", re.I)
CITED_RE = re.compile(r"(?:\[\d+(?:[-,]\d+)*\]|previous studies|prior work|et al\.)", re.I)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def extract_baseline_candidates(corpus: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic baseline KG candidates from corpus_index.json when no curated draft exists."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    merge_decisions: list[dict[str, Any]] = []
    non_merge_conflicts: list[dict[str, Any]] = []

    abbr_map: dict[str, list[dict[str, str]]] = {}
    node_idx = 0
    edge_idx = 0

    for doc in corpus.get("documents", []):
        sid = doc["source_id"]
        has_pdf = bool(doc.get("has_pdf_pages", False))
        paras = doc.get("paragraphs", [])
        if not paras:
            continue

        # Study instance node (paper-scoped)
        node_idx += 1
        study_nid = f"N{node_idx}"
        first_p = paras[0]
        nodes.append(
            {
                "node_id": study_nid,
                "canonical_name": f"{sid}: {doc.get('title', sid)}",
                "entity_type": "Sample",
                "aliases": [sid],
                "source_ids": [sid],
                "scope": "paper_scoped_instance",
                "provenance": [
                    {
                        "source_id": sid,
                        "paragraph_id": first_p["paragraph_id"],
                        "section": first_p.get("section", "body"),
                        "page": first_p.get("page") if has_pdf else None,
                        "verbatim_excerpt": first_p["text"][:220],
                    }
                ],
            }
        )

        seen_terms_in_doc: set[str] = set()
        for p in paras:
            txt = p["text"]
            for full_term, abbr in ABBR_RE.findall(txt):
                full_clean = norm_ws(full_term)
                abbr_map.setdefault(abbr, []).append(
                    {
                        "source_id": sid,
                        "full_term": full_clean,
                        "paragraph_id": p["paragraph_id"],
                        "section": p.get("section", "body"),
                        "excerpt": txt[:200],
                    }
                )
                key = abbr.lower()
                if key not in seen_terms_in_doc:
                    seen_terms_in_doc.add(key)
                    node_idx += 1
                    term_nid = f"N{node_idx}"
                    nodes.append(
                        {
                            "node_id": term_nid,
                            "canonical_name": f"{full_clean} ({abbr}) [{sid}]",
                            "entity_type": "Method",
                            "aliases": [full_clean, abbr],
                            "source_ids": [sid],
                            "scope": "paper_scoped_instance",
                            "provenance": [
                                {
                                    "source_id": sid,
                                    "paragraph_id": p["paragraph_id"],
                                    "section": p.get("section", "body"),
                                    "page": p.get("page") if has_pdf else None,
                                    "verbatim_excerpt": txt[:220],
                                }
                            ],
                        }
                    )
                    edge_idx += 1
                    origin = "speculative" if HEDGED_RE.search(txt) else ("cited_review" if CITED_RE.search(txt) else "author_direct")
                    edges.append(
                        {
                            "edge_id": f"E{edge_idx}",
                            "source_node": study_nid,
                            "relation_type": "USES",
                            "target_node": term_nid,
                            "source_id": sid,
                            "conditions": f"section={p.get('section', 'body')}",
                            "assertion_origin": origin,
                            "evidence_strength": "strong_direct" if origin == "author_direct" else "indirect_or_cited",
                            "provenance": [
                                {
                                    "source_id": sid,
                                    "paragraph_id": p["paragraph_id"],
                                    "section": p.get("section", "body"),
                                    "page": p.get("page") if has_pdf else None,
                                    "verbatim_excerpt": txt[:220],
                                }
                            ],
                        }
                    )

            for m in METRIC_RE.findall(txt):
                mkey = m.lower()
                if mkey not in seen_terms_in_doc:
                    seen_terms_in_doc.add(mkey)
                    node_idx += 1
                    met_nid = f"N{node_idx}"
                    nodes.append(
                        {
                            "node_id": met_nid,
                            "canonical_name": f"{m} [{sid}]",
                            "entity_type": "Metric",
                            "aliases": [m],
                            "source_ids": [sid],
                            "scope": "paper_scoped_instance",
                            "provenance": [
                                {
                                    "source_id": sid,
                                    "paragraph_id": p["paragraph_id"],
                                    "section": p.get("section", "body"),
                                    "page": p.get("page") if has_pdf else None,
                                    "verbatim_excerpt": txt[:220],
                                }
                            ],
                        }
                    )
                    edge_idx += 1
                    origin = "speculative" if HEDGED_RE.search(txt) else ("cited_review" if CITED_RE.search(txt) else "author_direct")
                    edges.append(
                        {
                            "edge_id": f"E{edge_idx}",
                            "source_node": study_nid,
                            "relation_type": "MEASURED_BY",
                            "target_node": met_nid,
                            "source_id": sid,
                            "conditions": f"paper_scoped_metric in {p.get('section', 'body')}",
                            "assertion_origin": origin,
                            "evidence_strength": "strong_direct" if origin == "author_direct" else "indirect_or_cited",
                            "provenance": [
                                {
                                    "source_id": sid,
                                    "paragraph_id": p["paragraph_id"],
                                    "section": p.get("section", "body"),
                                    "page": p.get("page") if has_pdf else None,
                                    "verbatim_excerpt": txt[:220],
                                }
                            ],
                        }
                    )

    # Cross-paper acronym check: merge same concept term only as cross_paper_concept,
    # never merge distinct expansions or paper-scoped instances.
    for abbr, occs in abbr_map.items():
        sids = sorted({o["source_id"] for o in occs})
        expansions = sorted({o["full_term"].lower() for o in occs})
        if len(sids) > 1 and len(expansions) == 1:
            node_idx += 1
            concept_id = f"N{node_idx}"
            nodes.append(
                {
                    "node_id": concept_id,
                    "canonical_name": f"{occs[0]['full_term']} ({abbr})",
                    "entity_type": "Concept",
                    "aliases": [occs[0]["full_term"], abbr],
                    "source_ids": sids,
                    "scope": "cross_paper_concept",
                    "provenance": [
                        {
                            "source_id": o["source_id"],
                            "paragraph_id": o["paragraph_id"],
                            "section": o["section"],
                            "page": None,
                            "verbatim_excerpt": o["excerpt"],
                        }
                        for o in occs[:2]
                    ],
                }
            )
            merge_decisions.append(
                {
                    "merged_node_id": concept_id,
                    "variants": [occs[0]["full_term"], abbr],
                    "source_ids": sids,
                    "merge_basis": f"Identical expansion '{occs[0]['full_term']}' and abbreviation '{abbr}' across papers; merged only as abstract concept while preserving paper-scoped study/condition instances.",
                    "evidence_refs": [{"source_id": o["source_id"], "paragraph_id": o["paragraph_id"]} for o in occs[:2]],
                }
            )
        elif len(sids) > 1 and len(expansions) > 1:
            non_merge_conflicts.append(
                {
                    "conflict_id": f"NMC-{abbr}",
                    "candidate_term": abbr,
                    "source_ids": sids,
                    "reason": f"Abbreviation '{abbr}' expands to different terms across papers ({expansions}); kept strictly separate.",
                    "kept_separate_entities": [f"{o['full_term']} ({o['source_id']})" for o in occs],
                }
            )

    if len(corpus.get("documents", [])) > 1 and not non_merge_conflicts:
        sids = [d["source_id"] for d in corpus.get("documents", [])]
        non_merge_conflicts.append(
            {
                "conflict_id": "NMC-INSTANCE-ISOLATION",
                "candidate_term": "study_samples_conditions_and_metrics",
                "source_ids": sids,
                "reason": "Independent papers use separate physical samples, experimental conditions, and numerical results; sharing terminology does not permit merging instance nodes or quantitative conclusions.",
                "kept_separate_entities": [f"{sid}_study_instance" for sid in sids],
            }
        )

    return {
        "nodes": nodes,
        "edges": edges,
        "merge_decisions": merge_decisions,
        "non_merge_conflicts": non_merge_conflicts,
    }


def run_queries(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], corpus: dict[str, Any], custom_queries: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if custom_queries and len(custom_queries) >= 3:
        return custom_queries

    node_by_id = {n["node_id"]: n for n in nodes}
    queries: list[dict[str, Any]] = []

    # Query 1: Paper-scoped methods and metrics per study
    q1_nodes = [n["node_id"] for n in nodes if n.get("entity_type") in ("Sample", "Method", "Metric")][:10]
    q1_edges = [e["edge_id"] for e in edges if e["source_node"] in q1_nodes and e["target_node"] in q1_nodes][:10]
    q1_evs = [
        {"source_id": e["source_id"], "paragraph_id": e["provenance"][0]["paragraph_id"], "verbatim_excerpt": e["provenance"][0]["verbatim_excerpt"]}
        for e in edges if e["edge_id"] in q1_edges and e.get("provenance")
    ]
    queries.append(
        {
            "query_id": "Q1_STUDY_METHODS_METRICS",
            "query_text": "Which methods and evaluation metrics are directly reported in each independent paper, anchored to paragraph provenance?",
            "subgraph_node_ids": q1_nodes,
            "subgraph_edge_ids": q1_edges,
            "answer_summary": f"Retrieved {len(q1_nodes)} paper-scoped nodes and {len(q1_edges)} directed evidence edges across {len(corpus.get('documents', []))} independent document(s).",
            "evidence_refs": q1_evs,
            "unconfirmed_or_missing": ["Any metrics or methods not explicitly stated in the supplied paragraphs remain unconfirmed."],
        }
    )

    # Query 2: Cross-paper concept alignment vs non-merge boundaries
    cross_nodes = [n["node_id"] for n in nodes if n.get("scope") == "cross_paper_concept" or len(n.get("source_ids", [])) > 1]
    q2_evs = []
    for nid in cross_nodes[:6]:
        n = node_by_id[nid]
        if n.get("provenance"):
            p0 = n["provenance"][0]
            q2_evs.append({"source_id": p0["source_id"], "paragraph_id": p0["paragraph_id"], "verbatim_excerpt": p0["verbatim_excerpt"]})
    queries.append(
        {
            "query_id": "Q2_CROSS_PAPER_ALIGNMENT",
            "query_text": "Which concepts appear across multiple independent papers, and which paper-scoped instances must remain unmerged?",
            "subgraph_node_ids": cross_nodes,
            "subgraph_edge_ids": [],
            "answer_summary": f"Found {len(cross_nodes)} cross-paper aligned concept node(s); all physical samples, datasets, and numeric conditions remain isolated per source_id.",
            "evidence_refs": q2_evs,
            "unconfirmed_or_missing": [] if cross_nodes else ["No verified identical concept aliases confirmed across papers without risking conflation."],
        }
    )

    # Query 3: Direct evidence vs cited/speculative assertions & missing-data check
    non_direct_edges = [e for e in edges if e.get("assertion_origin") != "author_direct"]
    direct_edges = [e for e in edges if e.get("assertion_origin") == "author_direct"]
    q3_edges = [e["edge_id"] for e in (non_direct_edges[:4] + direct_edges[:4])]
    q3_nodes = sorted({e["source_node"] for e in edges if e["edge_id"] in q3_edges} | {e["target_node"] for e in edges if e["edge_id"] in q3_edges})
    q3_evs = [
        {"source_id": e["source_id"], "paragraph_id": e["provenance"][0]["paragraph_id"], "verbatim_excerpt": e["provenance"][0]["verbatim_excerpt"]}
        for e in edges if e["edge_id"] in q3_edges and e.get("provenance")
    ]
    queries.append(
        {
            "query_id": "Q3_EVIDENCE_ORIGIN_AND_GAPS",
            "query_text": "Which relations are direct author findings versus cited prior work or speculative claims, and what cannot be determined from text alone?",
            "subgraph_node_ids": q3_nodes,
            "subgraph_edge_ids": q3_edges,
            "answer_summary": f"Classified {len(direct_edges)} author_direct edge(s) and {len(non_direct_edges)} cited_review/speculative edge(s).",
            "evidence_refs": q3_evs,
            "unconfirmed_or_missing": [
                "Underlying experimental raw tables, image pixels, and supplementary files not supplied in input are excluded from inference."
            ],
        }
    )

    return queries


def build_result(case_json_path: Path, corpus_json_path: Path, draft_path: Path | None) -> dict[str, Any]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8")) if case_json_path.exists() else {}
    corpus = json.loads(corpus_json_path.read_text(encoding="utf-8"))

    if draft_path and draft_path.exists():
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        nodes = draft.get("nodes", [])
        edges = draft.get("edges", [])
        merge_decisions = draft.get("merge_decisions", [])
        non_merge_conflicts = draft.get("non_merge_conflicts", [])
        custom_queries = draft.get("queries")
        uncertainties = draft.get("uncertainties", [])
        status_override = draft.get("status")
        status_reason_override = draft.get("status_reason")
    else:
        base = extract_baseline_candidates(corpus)
        nodes = base["nodes"]
        edges = base["edges"]
        merge_decisions = base["merge_decisions"]
        non_merge_conflicts = base["non_merge_conflicts"]
        custom_queries = None
        uncertainties = []
        status_override = None
        status_reason_override = None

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

    # Collect flat evidence[] from nodes & edges
    evidence: list[dict[str, Any]] = []
    seen_ev: set[tuple[str, str, str]] = set()
    for n in nodes:
        for pv in n.get("provenance", []):
            key = (pv["source_id"], pv["paragraph_id"], pv["verbatim_excerpt"][:80])
            if key not in seen_ev:
                seen_ev.add(key)
                ev_item: dict[str, Any] = {
                    "element_id": n["node_id"],
                    "source_id": pv["source_id"],
                    "paragraph_id": pv["paragraph_id"],
                    "section": pv.get("section", "body"),
                    "verbatim_excerpt": pv["verbatim_excerpt"],
                }
                if pv.get("page") is not None:
                    ev_item["page"] = pv["page"]
                evidence.append(ev_item)
    for e in edges:
        for pv in e.get("provenance", []):
            key = (pv["source_id"], pv["paragraph_id"], pv["verbatim_excerpt"][:80])
            if key not in seen_ev:
                seen_ev.add(key)
                ev_item = {
                    "element_id": e["edge_id"],
                    "source_id": pv["source_id"],
                    "paragraph_id": pv["paragraph_id"],
                    "section": pv.get("section", "body"),
                    "verbatim_excerpt": pv["verbatim_excerpt"],
                }
                if pv.get("page") is not None:
                    ev_item["page"] = pv["page"]
                evidence.append(ev_item)

    if corpus.get("warnings") and not uncertainties:
        for w in corpus["warnings"]:
            uncertainties.append({"issue_type": "corpus_warning", "description": w})

    if not any(not d["has_pdf_pages"] for d in docs_summary):
        pass
    else:
        if not any(u.get("issue_type") == "pagination_boundary" for u in uncertainties if isinstance(u, dict)):
            uncertainties.append(
                {
                    "issue_type": "pagination_boundary",
                    "description": "Source material uses paragraph/JATS IDs without original PDF pagination; paragraph_id is used for provenance instead of fabricated page numbers.",
                }
            )

    status = status_override or ("partial" if any(d["paragraph_count"] == 0 for d in docs_summary) else "success")
    status_reason = status_reason_override or (
        f"Constructed provenance-bound knowledge graph with {len(nodes)} nodes, {len(edges)} edges, "
        f"and {len(queries)} executed queries across {len(docs_summary)} document(s)."
    )

    return {
        "case_id": case_data.get("case_id", corpus.get("case_id", "")),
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
        "evidence": evidence,
        "uncertainties": uncertainties,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and query evidence-bound literature knowledge graph.")
    parser.add_argument("--case-json", type=Path, required=True)
    parser.add_argument("--corpus-json", type=Path, required=True)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    res = build_result(args.case_json, args.corpus_json, args.draft)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_file = args.out_dir / "result.json"
    out_file.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"written": str(out_file), "nodes": len(res["result"]["nodes"]), "edges": len(res["result"]["edges"]), "queries": len(res["result"]["queries"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
