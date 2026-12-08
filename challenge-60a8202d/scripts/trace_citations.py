#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) direction-aware citation tracer,
identity consolidator, similarity scorer, and path explainer for challenge-60a8202d.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import zlib
from collections import deque
from pathlib import Path
from typing import Any

DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.I)
VALID_DOI_RE = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Za-z0-9]+$")
PLACEHOLDER_DOI_RE = re.compile(r"^10\.0{4,}/|/(?:todo|tbd|placeholder|invalid)\b", re.I)
VERSION_TAG_RE = re.compile(r"\s*(?:\((?:preprint|arxiv|v\d+)\)|\[(?:preprint|arxiv|v\d+)\])\s*$", re.I)
NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
WS_RE = re.compile(r"\s+")


def norm_doi(val: Any) -> str:
    if not val:
        return ""
    return DOI_PREFIX_RE.sub("", str(val).strip()).lower().strip()


def is_broken_doi(doi: str) -> bool:
    if not doi or doi == "missing":
        return False
    return not VALID_DOI_RE.match(doi) or bool(PLACEHOLDER_DOI_RE.search(doi))


def norm_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper().strip()


def norm_title(val: Any) -> str:
    if not val:
        return ""
    cleaned = VERSION_TAG_RE.sub("", str(val).strip())
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", cleaned.lower())).strip()


def title_jaccard(t1: str, t2: str) -> float:
    s1 = set(norm_title(t1).split())
    s2 = set(norm_title(t2).split())
    return (len(s1 & s2) / len(s1 | s2)) if (s1 and s2) else 0.0


def parse_year(val: Any) -> int | None:
    if val is None:
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def extract_author_surnames(authors: Any) -> list[str]:
    if not authors:
        return []
    items: list[str] = []
    if isinstance(authors, list):
        for a in authors:
            if isinstance(a, dict):
                items.append(str(a.get("family") or a.get("last") or a.get("name") or ""))
            else:
                items.append(str(a))
    else:
        raw = str(authors)
        sep = ";" if ";" in raw else (" and " if " and " in raw else None)
        items = raw.split(sep) if sep else [raw]

    surnames: list[str] = []
    for raw_name in items:
        name = raw_name.strip()
        if not name:
            continue
        if "," in name:
            sn = norm_title(name.split(",", 1)[0])
        else:
            parts = norm_title(name).split()
            sn = parts[-1] if parts else ""
        if sn and sn not in surnames:
            surnames.append(sn)
    return surnames


def extract_pdf_preview(pdf_path: Path, max_chars: int = 1500) -> dict[str, Any]:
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
        raw = pdf_path.read_bytes()
        chunks: list[str] = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", raw, re.DOTALL):
            st = m.group(1)
            try:
                st = zlib.decompress(st.strip())
            except zlib.error:
                pass
            for lit in re.finditer(rb"\(((?:\\.|[^\\)])*)\)\s*(?:Tj|')", st):
                chunks.append(lit.group(1).decode("latin-1", errors="replace"))
        if chunks:
            text = " ".join(chunks)[:max_chars]
            method = "stdlib_pdf_stream"
    return {"filename": pdf_path.name, "size_bytes": pdf_path.stat().st_size, "extraction_method": method, "preview": text.strip()}


def _parse_bibtex_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    i, n = 0, len(body)
    while i < n:
        m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*", body[i:])
        if not m:
            i += 1
            continue
        key = m.group(1).lower()
        i += m.end()
        if i >= n:
            break
        val = ""
        if body[i] == "{":
            depth, start = 1, i + 1
            i += 1
            while i < n and depth > 0:
                if body[i] == "{":
                    depth += 1
                elif body[i] == "}":
                    depth -= 1
                i += 1
            val = body[start : i - 1].replace("{", "").replace("}", "")
        elif body[i] == '"':
            start = i + 1
            i += 1
            while i < n and body[i] != '"':
                if body[i] == "\\" and i + 1 < n:
                    i += 2
                else:
                    i += 1
            val = body[start:i]
            i += 1
        else:
            m_bare = re.match(r"([^,\s}]+)", body[i:])
            if m_bare:
                val = m_bare.group(1)
                i += m_bare.end()
        fields[key] = WS_RE.sub(" ", val).strip()
    return fields


def _parse_bibtex(text: str, source_file: str) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    i, n = 0, len(text)
    while i < n:
        m = re.search(r"@\w+\s*\{\s*([^,\s]+)\s*,", text[i:])
        if not m:
            break
        key = m.group(1)
        start = i + m.end()
        depth, j = 1, start
        while j < n and depth > 0:
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
            j += 1
        body = text[start : j - 1]
        fields = _parse_bibtex_fields(body)
        nodes.append({
            "node_id": key,
            "title": fields.get("title", ""),
            "doi": fields.get("doi", ""),
            "authors": fields.get("author", ""),
            "year": fields.get("year"),
            "source_db": f"bibtex:{source_file}",
        })
        i = j
    return nodes


def _parse_ris(text: str, source_file: str) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    authors: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{2}-\s*(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur, authors = {"source_db": f"ris:{source_file}"}, []
        elif tag in ("TI", "T1"):
            cur["title"] = val
        elif tag in ("AU", "A1"):
            authors.append(val)
        elif tag in ("PY", "Y1"):
            cur["year"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag == "ID":
            cur["node_id"] = val
        elif tag == "ER":
            if authors:
                cur["authors"] = authors
            if cur.get("title") or cur.get("doi"):
                nodes.append(cur)
            cur, authors = {}, []
    return nodes


def _ingest_json_obj(obj: Any, rel: str, raw_nodes: list[dict[str, Any]], raw_edges: list[dict[str, Any]], import_states: list[dict[str, Any]]) -> None:
    if isinstance(obj, list):
        raw_nodes.extend(x for x in obj if isinstance(x, dict))
        return
    if not isinstance(obj, dict):
        return
    if "import" in rel.lower() or "incremental_import_state" in obj:
        import_states.append({"file": rel, **obj})
    for k in ("nodes", "papers", "documents"):
        if isinstance(obj.get(k), list):
            raw_nodes.extend(x for x in obj[k] if isinstance(x, dict))
    for k in ("edges", "citation_edges"):
        if isinstance(obj.get(k), list):
            raw_edges.extend(x for x in obj[k] if isinstance(x, dict))
    msg = obj.get("message")
    if isinstance(msg, dict):
        if isinstance(msg.get("items"), list):
            for item in msg["items"]:
                if isinstance(item, dict):
                    raw_nodes.append({"source_db": "crossref_local", **item})
        elif msg.get("DOI") or msg.get("title"):
            raw_nodes.append({"source_db": "crossref_local", **msg})
    if isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
        for item in obj["resultList"]["result"]:
            if isinstance(item, dict):
                raw_nodes.append({"source_db": "europepmc_local", **item})


def discover_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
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
                _ingest_json_obj(obj, rel, raw_nodes, raw_edges, import_states)
            except json.JSONDecodeError:
                continue
        elif ext == ".jsonl":
            for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.strip():
                    try:
                        _ingest_json_obj(json.loads(ln), rel, raw_nodes, raw_edges, import_states)
                    except json.JSONDecodeError:
                        continue
        elif ext == ".bib":
            raw_nodes.extend(_parse_bibtex(p.read_text(encoding="utf-8", errors="replace"), rel))
        elif ext == ".ris":
            raw_nodes.extend(_parse_ris(p.read_text(encoding="utf-8", errors="replace"), rel))
        elif ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                for row in csv.DictReader(fh, delimiter=delim):
                    if row.get("source") and row.get("target"):
                        raw_edges.append({"source_db": f"table:{rel}", **row})
                    elif row.get("title") or row.get("doi") or row.get("node_id"):
                        raw_nodes.append({"source_db": f"table:{rel}", **row})
        elif ext == ".pdf":
            pdf_previews.append(extract_pdf_preview(p))

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "seed_ids": [str(s) for s in seed_ids],
        "task_excerpt": task_text[:1000],
        "files_inventory": files_inventory,
        "raw_nodes": raw_nodes,
        "raw_edges": raw_edges,
        "import_states": import_states,
        "pdf_previews": pdf_previews,
    }


def _extract_year_from_raw(raw: dict[str, Any]) -> int | None:
    for k in ("year", "pub_year"):
        y = parse_year(raw.get(k))
        if y is not None:
            return y
    issued = raw.get("issued")
    if isinstance(issued, dict) and isinstance(issued.get("date-parts"), list) and issued["date-parts"]:
        dp = issued["date-parts"][0]
        if isinstance(dp, list) and dp:
            return parse_year(dp[0])
    return None


def analyze(input_dir: Path, max_hops: int = 3, title_threshold: float = 0.86) -> dict[str, Any]:
    inv = discover_inputs(input_dir)
    uncertainties: list[dict[str, Any]] = []
    canonical_nodes: list[dict[str, Any]] = []
    raw_to_canon: dict[str, str] = {}
    id_lookup: dict[str, str] = {}
    seen_id: dict[tuple[str, str], dict[str, Any]] = {}
    node_authors: dict[str, set[str]] = {}
    retracted_logged: set[str] = set()
    seed_set = set(inv["seed_ids"])

    def log_retracted(cid: str) -> None:
        if cid not in retracted_logged:
            retracted_logged.add(cid)
            uncertainties.append({
                "issue_type": "retracted_or_corrected_node",
                "node_id": cid,
                "description": f"Node {cid} is flagged retracted/corrected.",
                "manual_review_target": f"node:{cid}",
            })

    # Consolidate raw nodes (preprint/conference/journal versions -> single canonical node)
    for idx, raw in enumerate(inv["raw_nodes"], start=1):
        rid = str(raw.get("node_id") or raw.get("paper_id") or raw.get("id") or f"N-{idx:03d}")
        title_raw = raw.get("title") or raw.get("article-title") or ""
        if isinstance(title_raw, list):
            title_raw = title_raw[0] if title_raw else ""
        title = str(title_raw).strip()
        ntitle = norm_title(title)
        doi = norm_doi(raw.get("doi") or raw.get("DOI"))
        pmid = norm_id(raw.get("pmid") or raw.get("PMID"))
        arxiv_id = norm_id(raw.get("arxiv_id") or raw.get("arxiv"))
        year = _extract_year_from_raw(raw)
        surnames = extract_author_surnames(raw.get("authors") or raw.get("author"))
        surname = surnames[0] if surnames else ""
        version_of = str(raw.get("version_of") or "").strip()
        is_seed = bool(raw.get("is_seed")) or (rid in seed_set)
        status_txt = str(raw.get("status") or "")
        retracted = (
            bool(raw.get("retracted") or raw.get("corrected") or raw.get("erratum"))
            or bool(re.search(r"retract|errat(?:um|a)|corrigend(?:um|a)|correct(?:ed|ion)|withdrawn", status_txt, re.I))
        )
        broken_doi_flag = is_broken_doi(doi)
        if broken_doi_flag:
            uncertainties.append({
                "issue_type": "broken_doi",
                "node_id": rid,
                "description": f"Malformed or invalid DOI {doi!r} on {rid}.",
                "manual_review_target": f"node:{rid}",
            })

        target: dict[str, Any] | None = None
        merge_reason = ""
        if version_of and version_of in raw_to_canon:
            cid = raw_to_canon[version_of]
            target = next((n for n in canonical_nodes if n["canonical_node_id"] == cid), None)
            merge_reason = f"explicit_version_of:{version_of}"
        if not target:
            for k, val in (("doi", doi), ("pmid", pmid), ("arxiv_id", arxiv_id)):
                if k == "doi" and broken_doi_flag:
                    continue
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
                        a_mismatch = bool(surname and cand["first_author_surname"] and surname != cand["first_author_surname"])
                        y_mismatch = bool(year is not None and cand["year"] is not None and abs(year - cand["year"]) > 3)
                        if a_mismatch or y_mismatch:
                            uncertainties.append({
                                "issue_type": "author_year_mismatch",
                                "node_id": rid,
                                "description": f"Metadata mismatch on shared {k}={val} between {rid} ({surname}, {year}) and {cand['canonical_node_id']} ({cand['first_author_surname']}, {cand['year']}).",
                                "manual_review_target": f"node:{rid}",
                            })
                        target = cand
                        merge_reason = f"exact_{k}:{val}"
                    break
        if not target and ntitle:
            for cand in canonical_nodes:
                sim = title_jaccard(ntitle, cand["norm_title"])
                if sim >= title_threshold:
                    a_ok = not surname or not cand["first_author_surname"] or surname == cand["first_author_surname"]
                    y_ok = year is None or cand["year"] is None or abs(year - cand["year"]) <= 3
                    if a_ok and y_ok:
                        target = cand
                        merge_reason = f"title_author_version_match:sim={sim:.2f}"
                        break
                    uncertainties.append({
                        "issue_type": "author_year_mismatch",
                        "node_id": rid,
                        "description": f"Title match (sim={sim:.2f}) rejected merge due to author/year mismatch: {rid} ({surname}, {year}) vs {cand['canonical_node_id']} ({cand['first_author_surname']}, {cand['year']}).",
                        "manual_review_target": f"node:{rid}",
                    })

        refs = list(raw.get("references") or raw.get("reference") or [])
        cited_by = list(raw.get("cited_by") or raw.get("citations") or raw.get("forward_citations") or [])

        if target is None:
            cid = rid if is_seed or rid not in {n["canonical_node_id"] for n in canonical_nodes} else f"CN-{len(canonical_nodes) + 1:03d}"
            node = {
                "canonical_node_id": cid,
                "raw_ids": [rid],
                "merged_versions": [],
                "title": title,
                "norm_title": ntitle,
                "doi": doi or "missing",
                "broken_doi": broken_doi_flag,
                "pmid": pmid,
                "arxiv_id": arxiv_id,
                "year": year,
                "first_author_surname": surname,
                "is_seed": is_seed,
                "retracted_or_corrected": retracted,
                "source_dbs": [str(raw.get("source_db") or "local_snapshot")],
                "references": refs,
                "cited_by": cited_by,
                "hop_distance": 0 if is_seed else None,
                "network_role": "seed" if is_seed else "parallel_related",
            }
            canonical_nodes.append(node)
            raw_to_canon[rid] = cid
            node_authors[cid] = set(surnames)
            for k, val in (("doi", doi), ("pmid", pmid), ("arxiv_id", arxiv_id)):
                if val and not (k == "doi" and broken_doi_flag):
                    seen_id[(k, val)] = node
                    id_lookup[val] = cid
            if retracted:
                log_retracted(cid)
        else:
            cid = target["canonical_node_id"]
            raw_to_canon[rid] = cid
            target["raw_ids"].append(rid)
            target["merged_versions"].append({"raw_id": rid, "basis": merge_reason, "source_db": str(raw.get("source_db") or "local_snapshot")})
            target["references"].extend(refs)
            target["cited_by"].extend(cited_by)
            node_authors[cid].update(surnames)
            sdb = str(raw.get("source_db") or "local_snapshot")
            if sdb not in target["source_dbs"]:
                target["source_dbs"].append(sdb)
            if is_seed:
                target["is_seed"] = True
                target["hop_distance"] = 0
                target["network_role"] = "seed"
            if retracted:
                target["retracted_or_corrected"] = True
                log_retracted(cid)

    canon_ids = {n["canonical_node_id"] for n in canonical_nodes}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    missing_hops_seen: set[tuple[str, str, str]] = set()

    def resolve_ref_target(ref: Any) -> tuple[str, str]:
        if isinstance(ref, dict):
            for key in ("node_id", "paper_id", "id", "key"):
                v = str(ref.get(key) or "").strip()
                if v in raw_to_canon:
                    return raw_to_canon[v], v
            d = norm_doi(ref.get("doi") or ref.get("DOI"))
            if d and d in id_lookup:
                return id_lookup[d], d
            p = norm_id(ref.get("pmid") or ref.get("PMID"))
            if p and p in id_lookup:
                return id_lookup[p], p
            a = norm_id(ref.get("arxiv_id") or ref.get("arxiv"))
            if a and a in id_lookup:
                return id_lookup[a], a
            return "", d or str(ref.get("article-title") or ref.get("title") or ref.get("key") or "unknown_ref")
        s = str(ref or "").strip()
        if s in raw_to_canon:
            return raw_to_canon[s], s
        nd = norm_doi(s)
        if nd in id_lookup:
            return id_lookup[nd], s
        ni = norm_id(s)
        if ni in id_lookup:
            return id_lookup[ni], s
        return "", s

    def record_missing_hop(src: str, missing_target: str, direction: str) -> None:
        key = (src, missing_target, direction)
        if missing_target and key not in missing_hops_seen:
            missing_hops_seen.add(key)
            uncertainties.append({
                "issue_type": "missing_hop",
                "node_id": src,
                "description": f"Unresolved {direction} link from {src} to missing/unindexed target {missing_target!r}.",
                "manual_review_target": f"node:{src}",
            })

    def add_edge(src: str, dst: str, etype: str, sdb: str) -> None:
        if src not in canon_ids or dst not in canon_ids or src == dst:
            return
        if (src, dst, etype) in seen_edges:
            return
        seen_edges.add((src, dst, etype))
        shared = sorted(node_authors.get(src, set()) & node_authors.get(dst, set()))
        is_self = bool(shared) and etype in ("cites_backward", "cited_by_forward")
        edges.append({
            "source_node_id": src,
            "target_node_id": dst,
            "edge_type": etype,
            "source_db": sdb,
            "is_self_citation": is_self,
            "shared_authors": shared,
        })

    for e in inv["raw_edges"]:
        raw_s = str(e.get("source") or e.get("source_node_id") or e.get("from") or "")
        raw_t = str(e.get("target") or e.get("target_node_id") or e.get("to") or "")
        s, s_lbl = resolve_ref_target(raw_s)
        t, t_lbl = resolve_ref_target(raw_t)
        etype = str(e.get("edge_type") or e.get("type") or "cites_backward")
        sdb = str(e.get("source_db") or "retained_reference_graph")
        if not s or not t:
            if not s and t:
                record_missing_hop(t, s_lbl, f"incoming_{etype}")
            else:
                record_missing_hop(s or s_lbl, t_lbl, etype)
            continue
        if etype in ("cites", "backward", "cites_backward"):
            add_edge(s, t, "cites_backward", sdb)
            add_edge(t, s, "cited_by_forward", sdb)
        elif etype in ("cited_by", "forward", "cited_by_forward"):
            add_edge(t, s, "cites_backward", sdb)
            add_edge(s, t, "cited_by_forward", sdb)
        else:
            add_edge(s, t, etype, sdb)

    # Build directed edges from node references[] and cited_by[]
    for n in canonical_nodes:
        cid = n["canonical_node_id"]
        for ref in n.get("references", []):
            ref_c, ref_lbl = resolve_ref_target(ref)
            if ref_c in canon_ids:
                add_edge(cid, ref_c, "cites_backward", "node_references")
                add_edge(ref_c, cid, "cited_by_forward", "node_references")
            else:
                record_missing_hop(cid, ref_lbl, "cites_backward")
        for citer in n.get("cited_by", []):
            cit_c, cit_lbl = resolve_ref_target(citer)
            if cit_c in canon_ids:
                add_edge(cit_c, cid, "cites_backward", "node_citations")
                add_edge(cid, cit_c, "cited_by_forward", "node_citations")
            else:
                record_missing_hop(cid, cit_lbl, "cited_by_forward")

    # Compute bibliographic coupling / co-citation signals with Jaccard + Salton Cosine scoring
    refs_of: dict[str, set[str]] = {cid: set() for cid in canon_ids}
    citers_of: dict[str, set[str]] = {cid: set() for cid in canon_ids}
    for e in edges:
        if e["edge_type"] == "cites_backward":
            refs_of[e["source_node_id"]].add(e["target_node_id"])
            citers_of[e["target_node_id"]].add(e["source_node_id"])

    related_signals: list[dict[str, Any]] = []
    node_list = sorted(canon_ids)
    for i in range(len(node_list)):
        for j in range(i + 1, len(node_list)):
            a, b = node_list[i], node_list[j]
            shared_refs = sorted(refs_of[a] & refs_of[b])
            if shared_refs:
                union_r = len(refs_of[a] | refs_of[b])
                denom_r = math.sqrt(len(refs_of[a]) * len(refs_of[b]))
                jacc = round(len(shared_refs) / union_r, 4) if union_r else 0.0
                cos = round(len(shared_refs) / denom_r, 4) if denom_r else 0.0
                related_signals.append({
                    "node_a": a,
                    "node_b": b,
                    "signal_type": "bibliographic_coupling",
                    "shared_anchors": shared_refs,
                    "shared_count": len(shared_refs),
                    "jaccard_similarity": jacc,
                    "cosine_similarity": cos,
                    "similarity_score": cos,
                })
            shared_citers = sorted(citers_of[a] & citers_of[b])
            if shared_citers:
                union_c = len(citers_of[a] | citers_of[b])
                denom_c = math.sqrt(len(citers_of[a]) * len(citers_of[b]))
                jacc = round(len(shared_citers) / union_c, 4) if union_c else 0.0
                cos = round(len(shared_citers) / denom_c, 4) if denom_c else 0.0
                related_signals.append({
                    "node_a": a,
                    "node_b": b,
                    "signal_type": "co_citation",
                    "shared_anchors": shared_citers,
                    "shared_count": len(shared_citers),
                    "jaccard_similarity": jacc,
                    "cosine_similarity": cos,
                    "similarity_score": cos,
                })
    related_signals.sort(key=lambda s: (-s["similarity_score"], -s["shared_count"], s["node_a"], s["node_b"]))

    # BFS shortest paths from seed(s)
    seeds = [n["canonical_node_id"] for n in canonical_nodes if n["is_seed"]]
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

    # Identify intermediate hops on multi-hop shortest paths as bridge candidates
    intermediate_hops: set[str] = set()
    citation_paths: list[dict[str, Any]] = []
    for n in canonical_nodes:
        cid = n["canonical_node_id"]
        if cid in dist and dist[cid] > 0:
            n["hop_distance"] = dist[cid]
            hops: list[dict[str, Any]] = []
            cur = cid
            while cur in parent_edge:
                pe = parent_edge[cur]
                hops.append({"from": pe["source_node_id"], "to": pe["target_node_id"], "edge_type": pe["edge_type"], "source_db": pe["source_db"]})
                cur = pe["source_node_id"]
            hops.reverse()
            citation_paths.append({"seed_id": origin_seed[cid], "target_id": cid, "hop_count": len(hops), "hops": hops})
            for h in hops[:-1]:
                if h["to"] not in seeds:
                    intermediate_hops.add(h["to"])

    for n in canonical_nodes:
        cid = n["canonical_node_id"]
        n.pop("norm_title", None)
        n.pop("first_author_surname", None)
        n.pop("references", None)
        n.pop("cited_by", None)
        if n["is_seed"]:
            n["network_role"] = "seed"
        elif n["retracted_or_corrected"]:
            n["network_role"] = "retracted_or_corrected"
        elif cid in dist and dist[cid] > 0:
            cp = next((p for p in citation_paths if p["target_id"] == cid), None)
            hop_dirs = [h["edge_type"] for h in cp["hops"]] if cp and cp.get("hops") else []
            if len(set(hop_dirs)) > 1:
                n["network_role"] = "parallel_related"
            elif cid in intermediate_hops:
                n["network_role"] = "bridge_node"
            elif hop_dirs and all(d == "cites_backward" for d in hop_dirs):
                n["network_role"] = "foundational_origin"
            elif hop_dirs and all(d == "cited_by_forward" for d in hop_dirs):
                n["network_role"] = "recent_followup"
            else:
                n["network_role"] = "parallel_related"
        elif n["hop_distance"] is None:
            n["hop_distance"] = -1

        # Preprint seed with zero forward citations warning
        if n["is_seed"] and (n.get("arxiv_id") or "preprint" in n.get("title", "").lower()) and not citers_of.get(cid):
            uncertainties.append({
                "issue_type": "missing_forward_citation_index",
                "node_id": cid,
                "description": f"Preprint seed {cid} has 0 local forward citations; index coverage may lag.",
                "manual_review_target": f"node:{cid}",
            })

    for e in edges:
        d_src = dist.get(e["source_node_id"])
        d_dst = dist.get(e["target_node_id"])
        if d_src is not None and d_dst is not None:
            e["hop_distance"] = max(d_src, d_dst)
        elif d_src is not None:
            e["hop_distance"] = d_src + 1
        elif d_dst is not None:
            e["hop_distance"] = d_dst + 1
        else:
            e["hop_distance"] = -1

    directed_edges = [e for e in edges if e["edge_type"] in ("cites_backward", "cited_by_forward")]
    self_cit_count = sum(1 for e in directed_edges if e["is_self_citation"])
    graph_summary = {
        "seed_count": len(seeds),
        "raw_node_count": len(inv["raw_nodes"]),
        "canonical_node_count": len(canonical_nodes),
        "edge_count": len(edges),
        "self_citation_count": self_cit_count,
        "self_citation_ratio": round(self_cit_count / len(directed_edges), 4) if directed_edges else 0.0,
    }

    if not seeds or not canonical_nodes:
        status = "cannot_determine"
    elif uncertainties:
        status = "partial"
    else:
        status = "success"

    return {
        "case_id": inv["case_id"],
        "status": status,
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
        "related_work_signals": related_signals,
        "stopping_criteria": {"max_hops": max_hops, "reason": "local_retained_graph_exhausted", "live_remote_expansion": "not_attempted_offline"},
        "uncertainties": uncertainties,
    }


def render_markdown(report: dict[str, Any]) -> str:
    gs = report["graph_summary"]
    lines = [
        f"# Citation Tracing & Network Discovery (`{report['case_id']}`)",
        "",
        f"- Seeds: **{gs['seed_count']}** | Raw nodes: **{gs['raw_node_count']}** | Canonical nodes: **{gs['canonical_node_count']}** | Edges: **{gs['edge_count']}** | Self-citations: **{gs['self_citation_count']}**",
        "",
        "## Shortest Verified Paths from Seeds",
    ]
    if not report["citation_paths"]:
        lines.append("- None")
    else:
        for cp in report["citation_paths"]:
            chain = " -> ".join(f"{h['from']} [{h['edge_type']}] {h['to']}" for h in cp["hops"])
            lines.append(f"- `{cp['seed_id']}` to `{cp['target_id']}` ({cp['hop_count']} hops): {chain}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Trace direction-aware citations and consolidate paper identities.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    parser.add_argument("--max-hops", type=int, default=3)
    args = parser.parse_args()

    res = analyze(Path(args.input_dir), max_hops=args.max_hops)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_out).write_text(render_markdown(res), encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "graph_summary": res["graph_summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
