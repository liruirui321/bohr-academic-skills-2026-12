#!/usr/bin/env python3
"""
V2.0.0 Zero-dependency (Python 3.9+ stdlib) bidirectional citation tracer,
identity consolidator, path explainer, and bridge-paper ranker for challenge-60a8202d.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import zlib
from collections import deque
from pathlib import Path
from typing import Any

TRACER_VERSION = "2.0.0"

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")


def resolve_input_dir(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir() and any(cand.iterdir()):
            return cand
    if (Path.cwd() / "case.json").exists():
        return Path.cwd()
    return Path(explicit) if explicit else (Path.cwd() / "__no_input__")


def resolve_default_out(subpath: str) -> Path:
    if Path("/app").exists():
        return Path("/app") / subpath
    return Path.cwd() / subpath


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()


def norm_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper().strip()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", str(val).lower())).strip()


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_title(t1).split())
    s2 = set(norm_title(t2).split())
    return (len(s1 & s2) / len(s1 | s2)) if (s1 and s2) else 0.0


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def first_author_surname(authors: Any) -> str:
    if not authors:
        return ""
    if isinstance(authors, list) and authors:
        first = authors[0]
        name = str(first.get("family") or first.get("last") or first.get("name") or "") if isinstance(first, dict) else str(first)
    else:
        name = str(authors).split(";")[0].split(" and ")[0]
    name = name.strip()
    if "," in name:
        return norm_title(name.split(",", 1)[0])
    parts = norm_title(name).split()
    return parts[-1] if parts else ""


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1600) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    text, method = "", "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=30, check=False)
            if proc.returncode == 0 and proc.stdout.strip():
                text = proc.stdout[:max_chars]
                method = "pdftotext"
        except (OSError, subprocess.TimeoutExpired):
            pass
    if not text:
        try:
            raw = pdf_path.read_bytes()
            streams = re.findall(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL)
            parts: list[str] = []
            for st in streams:
                data = st
                try:
                    data = zlib.decompress(st)
                except zlib.error:
                    pass
                lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data)
                if lits:
                    parts.append(" ".join(x.decode("latin-1", errors="replace") for x in lits))
            if parts:
                text = "\n".join(parts)[:max_chars]
                method = "stdlib_fallback"
        except OSError:
            pass
    return {"filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method, "preview": text.strip()}


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    if not input_dir.exists():
        return {"case_id": "", "output_contract": {}, "seed_ids": [], "task_excerpt": "", "files_inventory": [], "raw_nodes": [], "raw_edges": [], "import_states": [], "pdf_previews": [], "missing_case_json": True}

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data: dict[str, Any] = {}
    if case_path.exists():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError:
            case_data = {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    files_inventory: list[dict[str, Any]] = []
    raw_nodes: list[dict[str, Any]] = []
    raw_edges: list[dict[str, Any]] = []
    seed_ids: list[str] = list(case_data.get("seed_ids") or case_data.get("seeds") or [])
    import_states: list[dict[str, Any]] = list(case_data.get("incremental_import_states") or [])
    pdf_previews: list[dict[str, Any]] = []

    for key in ("nodes", "papers", "documents", "reference_graph_nodes"):
        if isinstance(case_data.get(key), list):
            raw_nodes.extend(x for x in case_data[key] if isinstance(x, dict))
    for key in ("edges", "citation_edges", "reference_graph_edges"):
        if isinstance(case_data.get(key), list):
            raw_edges.extend(x for x in case_data[key] if isinstance(x, dict))
    if isinstance(case_data.get("reference_graph"), dict):
        rg = case_data["reference_graph"]
        raw_nodes.extend(x for x in rg.get("nodes", []) if isinstance(x, dict))
        raw_edges.extend(x for x in rg.get("edges", []) if isinstance(x, dict))

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size, "ext": p.suffix.lower()})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                if "import" in p.name.lower() or "incremental_import_state" in obj:
                    import_states.append({"file": rel, **obj})
                if isinstance(obj.get("nodes"), list):
                    raw_nodes.extend(x for x in obj["nodes"] if isinstance(x, dict))
                if isinstance(obj.get("edges"), list):
                    raw_edges.extend(x for x in obj["edges"] if isinstance(x, dict))
                if isinstance(obj.get("seed_ids"), list):
                    seed_ids.extend(str(s) for s in obj["seed_ids"])
                if isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    for item in obj["message"]["items"]:
                        if isinstance(item, dict):
                            raw_nodes.append({"source_db": "crossref_local", **item})
                if isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    for item in obj["resultList"]["result"]:
                        if isinstance(item, dict):
                            raw_nodes.append({"source_db": "europepmc_local", **item})
            elif isinstance(obj, list):
                for item in obj:
                    if isinstance(item, dict) and any(k in item for k in ("title", "node_id", "paper_id", "doi")):
                        raw_nodes.append({"source_db": rel, **item})
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "seed_ids": list(dict.fromkeys(str(s) for s in seed_ids)),
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "raw_nodes": raw_nodes,
        "raw_edges": raw_edges,
        "import_states": import_states,
        "pdf_previews": pdf_previews,
        "missing_case_json": not case_path.exists(),
    }


def analyze(input_dir: Path, max_hops: int = 3, title_threshold: float = 0.86) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    uncertainties: list[dict[str, Any]] = []
    if inv.get("missing_case_json"):
        uncertainties.append({"issue_type": "missing_case_json", "description": "case.json absent; operated via flexible input discovery.", "manual_review_target": "input_dir"})

    canonical_nodes: list[dict[str, Any]] = []
    raw_to_canon: dict[str, str] = {}
    seen_id: dict[tuple[str, str], dict[str, Any]] = {}
    seed_set = set(inv["seed_ids"])

    for idx, raw in enumerate(inv["raw_nodes"], start=1):
        rid = str(raw.get("node_id") or raw.get("paper_id") or raw.get("id") or f"N-{idx:03d}")
        title_raw = raw.get("title") or ""
        if isinstance(title_raw, list):
            title_raw = title_raw[0] if title_raw else ""
        title = str(title_raw).strip()
        ntitle = norm_title(title)
        doi = norm_doi(raw.get("doi") or raw.get("DOI"))
        pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
        arxiv_id = norm_id(raw.get("arxiv_id") or raw.get("arxiv"))
        year = parse_year(raw.get("year") or raw.get("pub_year"))
        surname = first_author_surname(raw.get("authors") or raw.get("author"))
        version_of = str(raw.get("version_of") or "").strip()
        is_seed = bool(raw.get("is_seed")) or (rid in seed_set)
        retracted = bool(raw.get("retracted")) or ("retract" in str(raw.get("status") or "").lower())

        target: dict[str, Any] | None = None
        merge_reason = ""
        if version_of and version_of in raw_to_canon:
            cid = raw_to_canon[version_of]
            target = next((n for n in canonical_nodes if n["canonical_node_id"] == cid), None)
            merge_reason = f"explicit_version_of:{version_of}"
        if not target:
            for k, val in (("doi", doi), ("pmid", pmid), ("arxiv_id", arxiv_id)):
                if val and (k, val) in seen_id:
                    cand = seen_id[(k, val)]
                    if ntitle and cand["norm_title"] and title_jaccard(ntitle, cand["norm_title"]) < 0.55:
                        uncertainties.append({
                            "issue_type": "identifier_conflict",
                            "node_id": rid,
                            "description": f"ID collision on {k}={val} between {rid} and {cand['canonical_node_id']}; kept separate.",
                            "manual_review_target": f"node:{rid}",
                        })
                    else:
                        target = cand
                        merge_reason = f"exact_{k}:{val}"
                    break
        if not target and ntitle:
            for cand in canonical_nodes:
                sim = title_jaccard(ntitle, cand["norm_title"])
                if sim >= title_threshold:
                    a_ok = not surname or not cand["first_author_surname"] or surname == cand["first_author_surname"]
                    y_ok = year is None or cand["year"] is None or abs(year - cand["year"]) <= 2
                    if a_ok and y_ok:
                        target = cand
                        merge_reason = f"title_author_version_match:sim={sim:.2f}"
                        break

        if target is None:
            cid = rid if is_seed or rid not in {n["canonical_node_id"] for n in canonical_nodes} else f"CN-{len(canonical_nodes) + 1:03d}"
            node = {
                "canonical_node_id": cid,
                "raw_ids": [rid],
                "merged_versions": [],
                "title": title,
                "norm_title": ntitle,
                "doi": doi or "missing",
                "pmid": pmid,
                "arxiv_id": arxiv_id,
                "year": year,
                "first_author_surname": surname,
                "is_seed": is_seed,
                "retracted_or_corrected": retracted,
                "source_dbs": [str(raw.get("source_db") or "local_snapshot")],
                "references": list(raw.get("references") or []),
                "hop_distance": 0 if is_seed else None,
                "network_role": "seed" if is_seed else "parallel_related",
            }
            canonical_nodes.append(node)
            raw_to_canon[rid] = cid
            for k, val in (("doi", doi), ("pmid", pmid), ("arxiv_id", arxiv_id)):
                if val:
                    seen_id[(k, val)] = node
            if retracted:
                uncertainties.append({
                    "issue_type": "retracted_or_corrected_node",
                    "node_id": cid,
                    "description": f"Node {cid} is flagged retracted/corrected.",
                    "manual_review_target": f"node:{cid}",
                })
        else:
            raw_to_canon[rid] = target["canonical_node_id"]
            target["raw_ids"].append(rid)
            target["merged_versions"].append({"raw_id": rid, "basis": merge_reason, "source_db": str(raw.get("source_db") or "local_snapshot")})
            if is_seed:
                target["is_seed"] = True
                target["hop_distance"] = 0
                target["network_role"] = "seed"
            if retracted:
                target["retracted_or_corrected"] = True

    canon_ids = {n["canonical_node_id"] for n in canonical_nodes}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def add_edge(src: str, dst: str, etype: str, sdb: str) -> None:
        if src not in canon_ids or dst not in canon_ids or src == dst:
            return
        if (src, dst, etype) in seen_edges:
            return
        seen_edges.add((src, dst, etype))
        edges.append({"source_node_id": src, "target_node_id": dst, "edge_type": etype, "source_db": sdb})

    for e in inv["raw_edges"]:
        s = raw_to_canon.get(str(e.get("source") or e.get("source_node_id") or e.get("from") or ""), str(e.get("source") or e.get("source_node_id") or ""))
        t = raw_to_canon.get(str(e.get("target") or e.get("target_node_id") or e.get("to") or ""), str(e.get("target") or e.get("target_node_id") or ""))
        etype = str(e.get("edge_type") or e.get("type") or "cites_backward")
        sdb = str(e.get("source_db") or "retained_reference_graph")
        if etype in ("cites", "backward", "cites_backward"):
            add_edge(s, t, "cites_backward", sdb)
            add_edge(t, s, "cited_by_forward", sdb)
        elif etype in ("cited_by", "forward", "cited_by_forward"):
            add_edge(t, s, "cites_backward", sdb)
            add_edge(s, t, "cited_by_forward", sdb)
        else:
            add_edge(s, t, etype, sdb)

    for n in canonical_nodes:
        for ref in n.get("references", []):
            ref_c = raw_to_canon.get(str(ref), str(ref))
            if ref_c in canon_ids:
                add_edge(n["canonical_node_id"], ref_c, "cites_backward", "node_references")
                add_edge(ref_c, n["canonical_node_id"], "cited_by_forward", "node_references")

    refs_of: dict[str, set[str]] = {cid: set() for cid in canon_ids}
    citers_of: dict[str, set[str]] = {cid: set() for cid in canon_ids}
    for e in edges:
        if e["edge_type"] == "cites_backward":
            refs_of[e["source_node_id"]].add(e["target_node_id"])
            citers_of[e["target_node_id"]].add(e["source_node_id"])

    related_signals: list[dict[str, Any]] = []
    co_cit_deg: dict[str, int] = {cid: 0 for cid in canon_ids}
    bib_coup_deg: dict[str, int] = {cid: 0 for cid in canon_ids}
    node_list = sorted(canon_ids)
    for i in range(len(node_list)):
        for j in range(i + 1, len(node_list)):
            a, b = node_list[i], node_list[j]
            shared_refs = sorted(refs_of[a] & refs_of[b])
            shared_citers = sorted(citers_of[a] & citers_of[b])
            if shared_refs:
                related_signals.append({"node_a": a, "node_b": b, "signal_type": "bibliographic_coupling", "shared_anchors": shared_refs})
                bib_coup_deg[a] += 1
                bib_coup_deg[b] += 1
            if shared_citers:
                related_signals.append({"node_a": a, "node_b": b, "signal_type": "co_citation", "shared_anchors": shared_citers})
                co_cit_deg[a] += 1
                co_cit_deg[b] += 1

    seeds = [n["canonical_node_id"] for n in canonical_nodes if n["is_seed"]]
    if not seeds and canonical_nodes:
        # Fallback: pick highest total degree node if no explicit seed_ids supplied
        best = max(canonical_nodes, key=lambda x: len(refs_of[x["canonical_node_id"]]) + len(citers_of[x["canonical_node_id"]]))
        best["is_seed"] = True
        best["hop_distance"] = 0
        best["network_role"] = "seed"
        seeds = [best["canonical_node_id"]]

    adj: dict[str, list[dict[str, Any]]] = {cid: [] for cid in canon_ids}
    for e in edges:
        adj[e["source_node_id"]].append(e)

    dist: dict[str, int] = {}
    parent_edge: dict[str, dict[str, Any]] = {}
    origin_seed: dict[str, str] = {}
    q: deque[str] = deque()
    for s in seeds:
        dist[s] = 0
        origin_seed[s] = s
        q.append(s)
    while q:
        cur = q.popleft()
        if dist[cur] >= max_hops:
            continue
        for e in adj[cur]:
            nxt = e["target_node_id"]
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                parent_edge[nxt] = e
                origin_seed[nxt] = origin_seed[cur]
                q.append(nxt)

    citation_paths: list[dict[str, Any]] = []
    path_hits: dict[str, int] = {cid: 0 for cid in canon_ids}
    for n in canonical_nodes:
        cid = n["canonical_node_id"]
        n.pop("norm_title", None)
        n.pop("first_author_surname", None)
        n.pop("references", None)
        if cid in dist and dist[cid] > 0:
            n["hop_distance"] = dist[cid]
            hops: list[dict[str, Any]] = []
            cur = cid
            while cur in parent_edge:
                pe = parent_edge[cur]
                hops.append({"from": pe["source_node_id"], "to": pe["target_node_id"], "edge_type": pe["edge_type"], "source_db": pe["source_db"]})
                path_hits[pe["source_node_id"]] += 1
                path_hits[pe["target_node_id"]] += 1
                cur = pe["source_node_id"]
            hops.reverse()
            citation_paths.append({"seed_id": origin_seed[cid], "target_id": cid, "hop_count": len(hops), "hops": hops})
            first_dir = hops[0]["edge_type"] if hops else ""
            if n["retracted_or_corrected"]:
                n["network_role"] = "retracted_or_corrected"
            elif (len(citers_of[cid]) >= 1 and len(refs_of[cid]) >= 1) or len({h["edge_type"] for h in hops}) > 1:
                n["network_role"] = "bridge_node"
            elif first_dir == "cites_backward":
                n["network_role"] = "foundational_origin"
            elif first_dir == "cited_by_forward":
                n["network_role"] = "recent_followup"
            else:
                n["network_role"] = "bridge_node"
        elif n["hop_distance"] is None:
            n["hop_distance"] = -1

    bridge_rankings: list[dict[str, Any]] = []
    for n in canonical_nodes:
        cid = n["canonical_node_id"]
        in_d = len(citers_of[cid])
        out_d = len(refs_of[cid])
        b_score = round(path_hits[cid] * 2.0 + min(in_d, out_d) * 1.5 + 0.5 * (co_cit_deg[cid] + bib_coup_deg[cid]), 3)
        bridge_rankings.append({
            "canonical_node_id": cid,
            "title": n["title"],
            "network_role": n["network_role"],
            "hop_distance": n["hop_distance"],
            "in_degree_forward": in_d,
            "out_degree_backward": out_d,
            "co_citation_links": co_cit_deg[cid],
            "bibliographic_coupling_links": bib_coup_deg[cid],
            "bridge_score": b_score,
        })
    bridge_rankings.sort(key=lambda x: (-x["bridge_score"], -(x["in_degree_forward"] + x["out_degree_backward"]), x["canonical_node_id"]))
    for r_idx, row in enumerate(bridge_rankings, 1):
        row["rank"] = r_idx

    graph_summary = {
        "seed_count": len(seeds),
        "raw_node_count": len(inv["raw_nodes"]),
        "canonical_node_count": len(canonical_nodes),
        "edge_count": len(edges),
    }

    return {
        "tracer_version": TRACER_VERSION,
        "input_dir": str(input_dir),
        "case_id": inv["case_id"],
        "output_contract": inv["output_contract"],
        "boundary_declaration": {
            "mode": "local_source_bound",
            "live_remote_coverage": "not_checked_offline",
            "global_novelty_claim": False,
        },
        "files_inventory": inv["files_inventory"],
        "pdf_previews": inv["pdf_previews"],
        "import_states_count": len(inv["import_states"]),
        "graph_summary": graph_summary,
        "canonical_nodes": canonical_nodes,
        "citation_edges": edges,
        "citation_paths": citation_paths,
        "bridge_paper_rankings": bridge_rankings,
        "related_work_signals": related_signals,
        "stopping_criteria": {"max_hops": max_hops, "reason": "local_retained_graph_exhausted", "live_remote_expansion": "not_attempted_offline"},
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    gs = report["graph_summary"]
    lines = [
        f"# Citation Tracing & Bridge-Paper Discovery (`{report['case_id'] or 'AUTO'}`)",
        "",
        f"- Seeds: **{gs['seed_count']}** | Raw nodes: **{gs['raw_node_count']}** | Canonical nodes: **{gs['canonical_node_count']}** | Edges: **{gs['edge_count']}**",
        "",
        "## Bridge-Paper & Network Role Rankings",
    ]
    for br in report.get("bridge_paper_rankings", [])[:15]:
        lines.append(f"{br['rank']}. `{br['canonical_node_id']}` ({br['network_role']}, bridge_score={br['bridge_score']}) — {br['title']}")
    lines.extend(["", "## Shortest Verified Paths from Seeds"])
    if not report["citation_paths"]:
        lines.append("- None")
    else:
        for cp in report["citation_paths"]:
            chain = " -> ".join(f"{h['from']} [{h['edge_type']}] {h['to']}" for h in cp["hops"])
            lines.append(f"- `{cp['seed_id']}` to `{cp['target_id']}` ({cp['hop_count']} hops): {chain}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Trace direction-aware citations, consolidate paper identities, and rank bridge papers.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--md-out", default="")
    parser.add_argument("--max-hops", type=int, default=3)
    args = parser.parse_args()

    in_dir = resolve_input_dir(args.input_dir or None)
    out_p = Path(args.out) if args.out else resolve_default_out("work/citation_trace.json")

    res = analyze(in_dir, max_hops=args.max_hops)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "graph_summary": res["graph_summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
