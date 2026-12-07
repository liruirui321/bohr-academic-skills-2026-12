#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib, optional fitz/pdftotext) multi-format research KB indexer,
SHA-256 deduplicator, temporal supersession vs conflict analyzer, bilingual CN/EN bigram BM25
retriever, and multi-hop cross-document bridge synthesizer for challenge-80dd5ddc.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

VERSION_RE = re.compile(
    r"(?:^|[_\-. ])(v\d+(?:\.\d+)?|draft|final|rev\d+|amended|superseded|deprecated)(?:$|[_\-. ])",
    re.I,
)
STEM_STRIP_RE = re.compile(
    r"[_\-. ]+(?:v\d+(?:\.\d+)?|draft|final|rev\d+|amended|superseded|deprecated|alias|copy|\(\d+\))$",
    re.I,
)
ASCII_TOK_RE = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
BRIDGE_ID_RE = re.compile(r"\b([A-Z]{1,6}-\d+[A-Z0-9-]*)\b")
BRIDGE_NAMED_RE = re.compile(r"\b(?:Protocol|SOP|Sample|Assay|Dataset|Method)\s+([A-Za-z0-9_.-]+)\b", re.I)
SUPERSEDES_RE = re.compile(
    r"(?:supersedes|replaces|obsoletes|deprecates|revises|替代|废止|作废|取代)\s+([A-Za-z0-9_.\-/]+(?:\s+v\d+(?:\.\d+)?)?)",
    re.I,
)
EFFECTIVE_DATE_RE = re.compile(
    r"(?:effective(?:\s+date|\s+from)?|approved(?:\s+on)?|生效日期|修订日期)\s*[:：]?\s*((?:19|20)\d{2}[-/]\d{1,2}[-/]\d{1,2})",
    re.I,
)
DEPRECATED_DOC_RE = re.compile(r"\b(?:DEPRECATED|SUPERSEDED|OBSOLETE|ARCHIVED)\b|已废止|已作废|已替代", re.I)
APPROVED_DOC_RE = re.compile(r"\b(?:APPROVED|CANONICAL|EFFECTIVE|SIGNED[- ]OFF)\b|已批准|正式生效", re.I)

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being", "what", "which",
    "who", "whom", "whose", "where", "when", "why", "how", "do", "does", "did", "in", "on",
    "at", "of", "for", "to", "from", "by", "with", "about", "as", "into", "through", "and",
    "or", "not", "this", "that", "these", "those", "it", "its", "can", "could", "would",
    "should", "used", "using", "file", "files", "kb", "local", "please", "tell", "give",
    "的", "了", "是", "在", "和", "与", "或", "吗", "呢", "啊", "请", "请问", "什么", "多少",
    "如何", "怎样", "是否", "哪些", "哪个", "哪里", "有", "对", "于", "把", "被", "将",
}


def tokenize(text: str) -> list[str]:
    low = (text or "").lower()
    tokens: list[str] = []
    for m in ASCII_TOK_RE.finditer(low):
        tok = m.group(0)
        tokens.append(tok)
        if any(sep in tok for sep in ("-", "_", ".")):
            for sub in re.split(r"[-_.]+", tok):
                if sub:
                    tokens.append(sub)
    for m in CJK_RUN_RE.finditer(low):
        run = m.group(0)
        for ch in run:
            tokens.append(ch)
        for i in range(len(run) - 1):
            tokens.append(run[i : i + 2])
    return tokens


def tokenize_query(text: str) -> list[str]:
    raw = tokenize(text)
    filtered = [t for t in raw if t not in STOPWORDS]
    # Keep CJK bigrams prioritized over bare single chars if bigrams exist
    cjk_bigrams = [t for t in filtered if len(t) == 2 and CJK_RUN_RE.fullmatch(t)]
    if cjk_bigrams:
        non_cjk_single = [t for t in filtered if not (len(t) == 1 and CJK_RUN_RE.fullmatch(t))]
        return non_cjk_single + cjk_bigrams
    return filtered or raw


def tokenize_base_concepts(text: str) -> set[str]:
    """One concept token per ASCII word/code (no sub-token inflation) plus CJK bigrams/chars."""
    low = (text or "").lower()
    concepts: set[str] = set()
    for m in ASCII_TOK_RE.finditer(low):
        tok = m.group(0)
        if tok not in STOPWORDS:
            concepts.add(tok)
    for m in CJK_RUN_RE.finditer(low):
        run = m.group(0)
        if len(run) == 1:
            if run not in STOPWORDS:
                concepts.add(run)
        else:
            for i in range(len(run) - 1):
                bg = run[i : i + 2]
                if bg not in STOPWORDS:
                    concepts.add(bg)
    return concepts


def infer_version_tag(path: str, text: str = "") -> str:
    m = VERSION_RE.findall(Path(path).stem)
    if m:
        return m[-1].lower()
    m_txt = re.search(r"\bversion\s*[:=]\s*(v?\d+(?:\.\d+)?|draft|final|superseded)\b", text[:400], re.I)
    if m_txt:
        return m_txt.group(1).lower()
    return "unversioned"


def infer_family_key(path: str) -> str:
    stem = Path(path).stem
    cleaned = stem
    for _ in range(3):
        nxt = STEM_STRIP_RE.sub("", cleaned)
        if nxt == cleaned:
            break
        cleaned = nxt
    return re.sub(r"[\s_\-]+", "_", cleaned.lower()).strip("_")


def extract_docx_chunks(path: Path) -> tuple[str, list[dict[str, Any]]]:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    chunks: list[dict[str, Any]] = []
    texts: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return "parse_error", []
            root = ET.fromstring(zf.read("word/document.xml"))
            body = root.find(f"{w_ns}body")
            if body is not None:
                p_idx = 0
                t_idx = 0
                for child in list(body):
                    if child.tag == f"{w_ns}p":
                        txt = "".join(t.text or "" for t in child.iter(f"{w_ns}t")).strip()
                        if txt:
                            p_idx += 1
                            texts.append(txt)
                            chunks.append({"locator": f"para={p_idx}", "text": txt, "verbatim_text": txt})
                    elif child.tag == f"{w_ns}tbl":
                        t_idx += 1
                        rows = []
                        for tr in child.findall(f".//{w_ns}tr"):
                            cells = ["".join(t.text or "" for t in tc.iter(f"{w_ns}t")).strip() for tc in tr.findall(f".//{w_ns}tc")]
                            if any(cells):
                                rows.append(" | ".join(cells))
                        if rows:
                            joined = "\n".join(rows)
                            texts.append(joined)
                            chunks.append({"locator": f"table={t_idx}", "text": joined, "verbatim_text": joined})
        return ("readable" if chunks else "empty"), chunks
    except Exception:
        return "parse_error", []


def read_text_with_status(path: Path) -> tuple[str, str, list[dict[str, Any]]]:
    if not os.access(path, os.R_OK):
        return "unreadable_permission", "", []
    suf = path.suffix.lower()
    if path.stat().st_size == 0:
        return "empty", "", []

    if suf == ".pdf":
        pdfinfo = shutil.which("pdfinfo")
        if pdfinfo:
            iproc = subprocess.run([pdfinfo, str(path)], capture_output=True, text=True, timeout=15, check=False)
            if re.search(r"Encrypted:\s*yes", iproc.stdout, re.I):
                return "encrypted", "", []
        txt = ""
        pages: list[str] = []
        pdftotext = shutil.which("pdftotext")
        used = False
        if pdftotext:
            proc = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, errors="replace", timeout=20, check=False)
            if proc.returncode == 0:
                txt = proc.stdout
                pages = txt.split("\f")
                if pages and not pages[-1].strip():
                    pages = pages[:-1]
                used = True
        if not used:
            try:
                import fitz  # type: ignore

                doc = fitz.open(str(path))
                if doc.needs_pass:
                    return "encrypted", "", []
                pages = [pg.get_text("text") for pg in doc]
                txt = "\f".join(pages)
                used = True
            except Exception:
                return "parse_error", "", []
        if len(re.sub(r"\s+", "", txt)) < 40:
            return "needs_ocr", txt, []
        chunks = []
        for pno, ptxt in enumerate(pages, 1):
            if ptxt.strip():
                chunks.append({"locator": f"page={pno}", "text": ptxt.strip(), "verbatim_text": ptxt.strip()})
        return "readable", txt, chunks

    if suf == ".docx":
        st, chunks = extract_docx_chunks(path)
        return st, "\n".join(c["text"] for c in chunks), chunks

    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "unreadable_permission", "", []

    if not txt.strip():
        return "empty", txt, []

    chunks: list[dict[str, Any]] = []
    if suf in (".csv", ".tsv"):
        delim = "\t" if suf == ".tsv" else ","
        raw_lines = txt.splitlines()
        header_cells: list[str] = []
        for idx, raw_line in enumerate(raw_lines, 1):
            if not raw_line.strip():
                continue
            row = next(csv.reader([raw_line], delimiter=delim), [])
            if idx == 1:
                header_cells = [c.strip() for c in row]
                chunks.append({"locator": f"row={idx}", "text": raw_line.strip(), "verbatim_text": raw_line.strip()})
            else:
                labeled = " | ".join(
                    f"{header_cells[j] if j < len(header_cells) else f'col{j+1}'}={c.strip()}"
                    for j, c in enumerate(row)
                )
                chunks.append({
                    "locator": f"row={idx}",
                    "text": f"{labeled}\n{raw_line.strip()}",
                    "verbatim_text": raw_line.strip(),
                })
        return "readable", txt, chunks

    if suf == ".jsonl":
        for idx, line in enumerate(txt.splitlines(), 1):
            if line.strip():
                chunks.append({"locator": f"line={idx}-{idx}", "text": line.strip(), "verbatim_text": line.strip()})
        return "readable", txt, chunks

    if suf == ".bib":
        entries = [e.strip() for e in re.split(r"(?m)^(?=@)", txt) if e.strip()]
        for idx, ent in enumerate(entries, 1):
            km = re.match(r"@\w+\s*\{\s*([^,\s]+)", ent)
            loc = f"entry={km.group(1)}" if km else f"entry={idx}"
            chunks.append({"locator": loc, "text": ent, "verbatim_text": ent})
        return "readable", txt, chunks

    if suf == ".ris":
        entries = [e.strip() for e in re.split(r"\nER\s*-\s*", txt) if e.strip()]
        for idx, ent in enumerate(entries, 1):
            chunks.append({"locator": f"record={idx}", "text": ent, "verbatim_text": ent})
        return "readable", txt, chunks

    lines = txt.splitlines()
    step = 20
    for start in range(0, len(lines), step):
        seg = "\n".join(lines[start : start + step]).strip()
        if seg:
            chunks.append({"locator": f"line={start + 1}-{min(start + step, len(lines))}", "text": seg, "verbatim_text": seg})
    return "readable", txt, chunks


def score_bm25(query_tokens: list[str], docs_tokens: list[list[str]], doc_idx: int, idf: dict[str, float], avg_dl: float) -> float:
    k1, b = 1.5, 0.75
    dtok = docs_tokens[doc_idx]
    if not dtok or not query_tokens:
        return 0.0
    tf = Counter(dtok)
    dl = len(dtok)
    score = 0.0
    for qt in query_tokens:
        if qt not in tf:
            continue
        f = tf[qt]
        score += idf.get(qt, 0.0) * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / max(avg_dl, 1.0)))
    return round(score, 4)


def extract_questions(case_data: dict[str, Any]) -> list[dict[str, str]]:
    qs: list[dict[str, str]] = []
    raw_qs = case_data.get("questions") or case_data.get("queries") or []
    if isinstance(raw_qs, list):
        for i, q in enumerate(raw_qs, 1):
            if isinstance(q, dict):
                qs.append({
                    "question_id": str(q.get("question_id") or q.get("id") or f"Q-{i:03d}"),
                    "question": str(q.get("question") or q.get("query") or q.get("prompt") or ""),
                })
            elif isinstance(q, str):
                qs.append({"question_id": f"Q-{i:03d}", "question": q})
    return qs


def analyze_supersession(text: str) -> dict[str, Any]:
    targets = [t.strip() for t in SUPERSEDES_RE.findall(text)]
    eff_m = EFFECTIVE_DATE_RE.search(text)
    is_dep = bool(DEPRECATED_DOC_RE.search(text))
    return {
        "supersedes_targets": targets,
        "effective_date": eff_m.group(1) if eff_m else "",
        "is_deprecated": is_dep,
        "is_approved": bool(APPROVED_DOC_RE.search(text)) and not is_dep,
    }


def extract_bridge_entities(text: str, question_text: str) -> list[str]:
    q_low = question_text.lower()
    bridges: list[str] = []
    for m in BRIDGE_ID_RE.findall(text):
        if m.lower() not in q_low and m not in bridges:
            bridges.append(m)
    for m in BRIDGE_NAMED_RE.findall(text):
        if m.lower() not in q_low and m not in bridges:
            bridges.append(m)
    return bridges[:6]


def index_and_query(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    inventory: list[dict[str, Any]] = []
    hash_groups: dict[str, list[str]] = defaultdict(list)
    family_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    all_chunks: list[dict[str, Any]] = []
    file_meta_map: dict[str, dict[str, Any]] = {}

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        rel = p.relative_to(input_dir).as_posix()
        try:
            sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        except OSError:
            sha = "unreadable"
        read_status, full_txt, chunks = read_text_with_status(p)
        vtag = infer_version_tag(rel, full_txt)
        fkey = infer_family_key(rel)
        sup_info = analyze_supersession(full_txt) if read_status == "readable" else {"supersedes_targets": [], "effective_date": "", "is_deprecated": False, "is_approved": False}
        rec = {
            "path": rel,
            "file_type": p.suffix.lower().lstrip(".") or "unknown",
            "size_bytes": p.stat().st_size,
            "sha256_prefix": sha,
            "read_status": read_status,
            "version_tag": vtag,
            "family_key": fkey,
            "effective_date": sup_info["effective_date"],
            "supersedes_targets": sup_info["supersedes_targets"],
            "is_deprecated": sup_info["is_deprecated"],
            "is_approved": sup_info["is_approved"],
        }
        inventory.append(rec)
        file_meta_map[rel] = rec
        if sha != "unreadable":
            hash_groups[sha].append(rel)
        if rel not in ("case.json", "task.md"):
            family_groups[fkey].append({
                "path": rel,
                "version_tag": vtag,
                "sha256_prefix": sha,
                **sup_info,
            })
            for ch in chunks:
                all_chunks.append({
                    "source_file": rel,
                    "version_tag": vtag,
                    "sha256_prefix": sha,
                    "locator": ch["locator"],
                    "text": ch["text"],
                    "verbatim_text": ch.get("verbatim_text", ch["text"]),
                })

    dup_groups = [
        {"duplicate_group_id": f"DUP-{i:03d}", "sha256_prefix": sha, "paths": paths}
        for i, (sha, paths) in enumerate(((s, ps) for s, ps in hash_groups.items() if len(ps) > 1), 1)
    ]

    # Classify version families: authoritative_supersession vs unresolved_conflict
    version_families: list[dict[str, Any]] = []
    superseded_paths_global: set[str] = set()
    conflict_family_paths: set[str] = set()

    for fk, mems in family_groups.items():
        if len({m["sha256_prefix"] for m in mems}) <= 1:
            continue
        superseding_mems = [m for m in mems if m["supersedes_targets"] or (m["is_approved"] and any(o["is_deprecated"] for o in mems))]
        if superseding_mems:
            canon = sorted(superseding_mems, key=lambda m: (m["effective_date"], m["version_tag"], -len(m["path"])), reverse=True)[0]
            sup_list = [m["path"] for m in mems if m["sha256_prefix"] != canon["sha256_prefix"]]
            superseded_paths_global.update(sup_list)
            res_mode = "authoritative_supersession"
            canon_path = canon["path"]
        else:
            res_mode = "unresolved_conflict"
            canon_path = ""
            sup_list = []
            conflict_family_paths.update(m["path"] for m in mems)

        version_families.append({
            "family_key": fk,
            "resolution_mode": res_mode,
            "canonical_active_path": canon_path,
            "superseded_paths": sup_list,
            "members": [{"path": m["path"], "version_tag": m["version_tag"], "sha256_prefix": m["sha256_prefix"]} for m in mems],
        })

    # Build BM25 index over chunks (both readable content and metadata path boost)
    docs_tokens = [tokenize(c["text"] + " " + c["source_file"]) for c in all_chunks]
    n_docs = len(docs_tokens)
    avg_dl = sum(len(t) for t in docs_tokens) / max(n_docs, 1)
    df: Counter[str] = Counter()
    for toks in docs_tokens:
        for t in set(toks):
            df[t] += 1
    idf = {t: math.log((n_docs - freq + 0.5) / (freq + 0.5) + 1.0) for t, freq in df.items()}

    unreadable_recs = [r for r in inventory if r["read_status"] != "readable" and r["path"] not in ("case.json", "task.md")]

    questions = extract_questions(case_data)
    retrieved_candidates: list[dict[str, Any]] = []
    for q in questions:
        qtext = q["question"]
        qtok = tokenize_query(qtext)
        q_unique = set(qtok)
        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, ch in enumerate(all_chunks):
            sc = score_bm25(qtok, docs_tokens, idx, idf, avg_dl)
            # Slightly prefer canonical active paths over superseded paths on tie
            if ch["source_file"] in superseded_paths_global:
                sc = round(sc * 0.65, 4)
            if sc > 0:
                scored.append((sc, ch))
        scored.sort(key=lambda x: x[0], reverse=True)

        active_scored = [pair for pair in scored if pair[1]["source_file"] not in superseded_paths_global] or scored
        top_passages = [
            {
                "score": sc,
                "source_file": ch["source_file"],
                "version_tag": ch["version_tag"],
                "sha256_prefix": ch["sha256_prefix"],
                "locator": ch["locator"],
                "excerpt": ch["verbatim_text"][:400],
            }
            for sc, ch in active_scored[:5]
        ]

        # Multi-hop pass 2: extract bridges from top-2 hop-1 chunks and query OTHER files
        multi_hop_chains: list[dict[str, Any]] = []
        hop1_cov_tokens: set[str] = set()
        for _, ch in scored[:2]:
            hop1_cov_tokens.update(set(tokenize(ch["text"])) & q_unique)

        for _, h1_ch in [pair for pair in scored if pair[1]["source_file"] not in superseded_paths_global][:2]:
            bridges = extract_bridge_entities(h1_ch["text"], qtext)
            if not bridges:
                continue
            unmatched_q = list(q_unique - hop1_cov_tokens)
            hop2_query = tokenize_query(" ".join(bridges)) + unmatched_q
            hop2_scored: list[tuple[float, dict[str, Any]]] = []
            for idx, ch in enumerate(all_chunks):
                if ch["source_file"] == h1_ch["source_file"] or ch["source_file"] in superseded_paths_global:
                    continue
                if not any(b.lower() in ch["text"].lower() for b in bridges):
                    continue
                sc2 = score_bm25(hop2_query, docs_tokens, idx, idf, avg_dl)
                if sc2 > 0:
                    hop2_scored.append((sc2, ch))
            hop2_scored.sort(key=lambda x: x[0], reverse=True)
            if hop2_scored:
                best2_sc, best2_ch = hop2_scored[0]
                multi_hop_chains.append({
                    "bridges": bridges,
                    "hop1": {
                        "source_file": h1_ch["source_file"],
                        "version_tag": h1_ch["version_tag"],
                        "sha256_prefix": h1_ch["sha256_prefix"],
                        "locator": h1_ch["locator"],
                        "excerpt": h1_ch["verbatim_text"][:300],
                    },
                    "hop2": {
                        "score": best2_sc,
                        "source_file": best2_ch["source_file"],
                        "version_tag": best2_ch["version_tag"],
                        "sha256_prefix": best2_ch["sha256_prefix"],
                        "locator": best2_ch["locator"],
                        "excerpt": best2_ch["verbatim_text"][:300],
                    },
                })
                if not any(tp["source_file"] == best2_ch["source_file"] and tp["locator"] == best2_ch["locator"] for tp in top_passages):
                    top_passages.append({
                        "score": best2_sc,
                        "source_file": best2_ch["source_file"],
                        "version_tag": best2_ch["version_tag"],
                        "sha256_prefix": best2_ch["sha256_prefix"],
                        "locator": best2_ch["locator"],
                        "excerpt": best2_ch["verbatim_text"][:400],
                    })

        # Evaluate coverage & suggested answer status using base concepts (avoids sub-token inflation)
        q_concepts = tokenize_base_concepts(qtext)
        combined_cov: set[str] = set()
        for tp in top_passages[:5]:
            tp_toks = set(tokenize(tp["excerpt"])) | tokenize_base_concepts(tp["excerpt"])
            combined_cov.update(tp_toks & q_concepts)
        cov_ratio = len(combined_cov) / max(len(q_concepts), 1)

        # Check unreadable file hit
        unreadable_hit = None
        for ur in unreadable_recs:
            u_toks = set(tokenize(Path(ur["path"]).stem))
            if u_toks & q_unique:
                unreadable_hit = ur
                break

        # Check conflict across top passages
        top_conflict = any(tp["source_file"] in conflict_family_paths for tp in top_passages[:4])
        # Check partial compound question (e.g. "A and B" where one clause is supported and another is missing)
        clauses = [c.strip() for c in re.split(r"\b(?:and|also|as well as)\b|[，；]|以及|并且", qtext, flags=re.I) if len(c.strip()) >= 6]
        PREAMBLE_RE = re.compile(r"^(?:请(?:根据|依据|结合|按|按要求)|根据|依据|基于|(?:according\s+to|based\s+on)\b)", re.I)
        clause_hits: list[str] = []
        clause_misses: list[str] = []
        if len(clauses) >= 2:
            for cl in clauses:
                if PREAMBLE_RE.search(cl) and not BRIDGE_ID_RE.search(cl) and len(cl) <= 28:
                    continue
                cl_toks = tokenize_base_concepts(cl)
                if not cl_toks:
                    continue
                cl_cov = len(cl_toks & combined_cov) / len(cl_toks)
                if cl_cov >= 0.50:
                    clause_hits.append(cl)
                elif cl_cov < 0.30:
                    clause_misses.append(cl)

        if clause_hits and clause_misses and not top_conflict:
            s_status = "partially_supported"
        elif unreadable_hit and cov_ratio < 0.45:
            s_status = "unreadable_or_restricted"
        elif not top_passages or cov_ratio < 0.40:
            s_status = "unreadable_or_restricted" if (unreadable_recs and cov_ratio < 0.40 and any(k in qtext.lower() for k in ("scan", "appendix", "pdf", "restricted", "ocr", "附件", "扫描"))) else "insufficient_evidence_in_kb"
        elif top_conflict:
            s_status = "conflicting_sources"
        else:
            s_status = "supported"

        retrieved_candidates.append({
            "question_id": q["question_id"],
            "question": qtext,
            "query_coverage": round(cov_ratio, 3),
            "suggested_answer_status": s_status,
            "missing_clauses": clause_misses,
            "unreadable_match": unreadable_hit["path"] if unreadable_hit else None,
            "multi_hop_chains": multi_hop_chains,
            "top_passages": top_passages,
        })

    any_non_supported = any(rc["suggested_answer_status"] != "supported" for rc in retrieved_candidates)
    rec_status = "partial" if any_non_supported else "success"

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "kb_boundary": "local_authorized_files_only",
        "status": rec_status,
        "file_inventory": inventory,
        "duplicate_groups": dup_groups,
        "version_families": version_families,
        "retrieved_candidates": retrieved_candidates,
    }


def render_markdown(idx_data: dict[str, Any]) -> str:
    lines = [
        f"# Research KB Index & Retrieval — `{idx_data.get('case_id', 'UNKNOWN')}`",
        "",
        f"- Files Inventoried: {len(idx_data['file_inventory'])}",
        f"- Duplicate Groups: {len(idx_data['duplicate_groups'])} | Multi-Version Families: {len(idx_data['version_families'])}",
        f"- Questions Indexed: {len(idx_data['retrieved_candidates'])}",
        f"- Recommended Status: {idx_data.get('status', 'partial')}",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Index research KB and retrieve grounded passages.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    idx_data = index_and_query(Path(args.input_dir))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(idx_data, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(idx_data), encoding="utf-8")
    print(json.dumps({"case_id": idx_data["case_id"], "files": len(idx_data["file_inventory"]), "status": idx_data["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
