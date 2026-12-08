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
    r"(?:^|[_\-. ])(v\d+(?:\.\d+)?|draft|final|rev\d+|amended|amendment|erratum|corrigendum|preprint|published|accepted|updated|superseded|deprecated)(?=$|[_\-. ])",
    re.I,
)
STEM_STRIP_RE = re.compile(
    r"[_\-. ]+(?:v\d+(?:\.\d+)?|draft|final|rev\d+|amended|amendment|erratum|corrigendum|preprint|published|accepted|updated|superseded|deprecated|alias|copy|(?:19|20)\d{2}(?:[-_]?\d{2}){0,2}|\(\d+\))$",
    re.I,
)
ASCII_TOK_RE = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
BRIDGE_ID_RE = re.compile(r"\b([A-Za-z]{1,6}[-_]\d+[A-Za-z0-9_-]*)\b")
BRIDGE_NAMED_RE = re.compile(r"\b(?:Protocol|SOP|Sample|Assay|Dataset|Method|Run|Catalyst)\s+([A-Za-z0-9_.-]+)\b", re.I)
SUPERSEDES_RE = re.compile(
    r"(?:supersedes|replaces|obsoletes|deprecates|revises|corrects|amends|替代|废止|作废|取代|更正)\s+([A-Za-z0-9_.\-/]+(?:\s+v\d+(?:\.\d+)?)?)",
    re.I,
)
EFFECTIVE_DATE_RE = re.compile(
    r"(?:effective(?:\s+date|\s+from)?|approved(?:\s+on)?|erratum(?:\s+date)?|published(?:\s+on)?|updated(?:\s+on)?|生效日期|修订日期|更正日期)\s*[:：]?\s*((?:19|20)\d{2}[-/]\d{1,2}[-/]\d{1,2})",
    re.I,
)
ERRATUM_DOC_RE = re.compile(r"\b(?:ERRATUM|CORRIGENDUM|AMENDMENT)\b|勘误|更正声明", re.I)
PREPRINT_DOC_RE = re.compile(r"\b(?:PREPRINT|bioRxiv|medRxiv|arXiv|SSRN)\b|预印本", re.I)
DRAFT_DOC_RE = re.compile(r"\bSTATUS\s*:\s*DRAFT\b|\bUNAPPROVED\s+DRAFT\b|草稿", re.I)
DEPRECATED_DOC_RE = re.compile(r"\b(?:DEPRECATED|SUPERSEDED|OBSOLETE|ARCHIVED)\b|已废止|已作废|已替代", re.I)
APPROVED_DOC_RE = re.compile(r"\b(?:APPROVED|CANONICAL|EFFECTIVE|SIGNED[- ]OFF|PUBLISHED)\b|已批准|正式生效|正式发布", re.I)
NUM_UNIT_VAL_RE = re.compile(
    r"(?:([+-]?\d+(?:\.\d+)?)\s*(%|°?\s*c\b|k\b|mm\b|um\b|μm\b|nm\b|mg/kg\b|ug/kg\b|μg/kg\b|mpa\b|kpa\b|kj/mol\b|kcal/mol\b|m2/g\b|h\^-1\b|rpm\b|h\b|hours?\b|min\b)|\bpH(?:\s+(?:was|is|set\s+to|adjusted\s+to|of|at))*\s*[:=]?\s*(\d+(?:\.\d+)?)\b)",
    re.I,
)
BILINGUAL_GROUPS: list[tuple[str, ...]] = [
    ("calcination", "焙烧", "煅烧"),
    ("dwell", "time", "duration", "保温", "停留", "时间"),
    ("temperature", "温度"),
    ("ghsv", "空速"),
    ("bet", "surface", "area", "比表面积"),
    ("catalyst", "催化剂"),
    ("support", "composition", "载体", "组分"),
    ("pressure", "压力"),
    ("ratio", "molar", "氢碳比", "摩尔比"),
    ("sample", "samples", "样品", "样本"),
    ("protocol", "method", "协议", "规程", "方法"),
    ("material", "materials", "材料"),
    ("solvent", "溶剂"),
    ("yield", "yields", "产率", "收率"),
    ("result", "results", "结果"),
    ("efficiency", "效率"),
    ("stability", "stable", "稳定", "稳定性"),
    ("use", "uses", "used", "using", "使用"),
    ("author", "authored", "作者"),
    ("concentration", "浓度"),
    ("centrifuge", "speed", "转速", "离心"),
    ("activation", "energy", "活化能"),
    ("buffer", "缓冲液"),
    ("erratum", "corrigendum", "勘误", "更正"),
]
_EQUIV_MAP: dict[str, tuple[str, ...]] = {}
for _grp in BILINGUAL_GROUPS:
    for _term in _grp:
        _EQUIV_MAP[_term] = _grp

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being", "what", "which",
    "who", "whom", "whose", "where", "when", "why", "how", "do", "does", "did", "in", "on",
    "at", "of", "for", "to", "from", "by", "with", "about", "as", "into", "through", "and",
    "or", "not", "this", "that", "these", "those", "it", "its", "can", "could", "would",
    "should", "used", "using", "file", "files", "kb", "local", "please", "tell", "give",
    "的", "了", "是", "在", "和", "与", "或", "吗", "呢", "啊", "请", "请问", "什么", "多少",
    "如何", "怎样", "是否", "哪些", "哪个", "哪里", "有", "对", "于", "把", "被", "将", "分别",
}
CJK_SPLIT_RE = re.compile(r"[的了是在和与或吗呢啊请把被将对用于中所及并]")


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
    # Expand bilingual CN/EN query equivalents for cross-lingual BM25 recall
    expanded = list(filtered)
    for t in filtered:
        if t in _EQUIV_MAP:
            for eq in _EQUIV_MAP[t]:
                if eq not in expanded:
                    expanded.append(eq)
    # Keep CJK bigrams prioritized over bare single chars if bigrams exist
    cjk_bigrams = [t for t in expanded if len(t) == 2 and CJK_RUN_RE.fullmatch(t)]
    if cjk_bigrams:
        non_cjk_single = [t for t in expanded if not (len(t) == 1 and CJK_RUN_RE.fullmatch(t))]
        return non_cjk_single + cjk_bigrams
    return expanded or raw


def concept_hit(concept: str, doc_tokens: set[str]) -> bool:
    if concept in doc_tokens:
        return True
    if concept in _EQUIV_MAP:
        return any(eq in doc_tokens for eq in _EQUIV_MAP[concept])
    return False


def tokenize_base_concepts(text: str) -> set[str]:
    """One concept token per ASCII word/code (no sub-token inflation) plus CJK bigrams/chars."""
    low = (text or "").lower()
    concepts: set[str] = set()
    for m in ASCII_TOK_RE.finditer(low):
        tok = m.group(0)
        if tok not in STOPWORDS:
            concepts.add(tok)
    for m in CJK_RUN_RE.finditer(low):
        for seg in CJK_SPLIT_RE.split(m.group(0)):
            if not seg:
                continue
            if len(seg) == 1:
                if seg not in STOPWORDS:
                    concepts.add(seg)
            else:
                for i in range(len(seg) - 1):
                    bg = seg[i : i + 2]
                    if bg not in STOPWORDS:
                        concepts.add(bg)
    return concepts


def infer_version_tag(path: str, text: str = "") -> str:
    m = [t.lower() for t in VERSION_RE.findall(Path(path).stem)]
    if "draft" in m or DRAFT_DOC_RE.search(text[:400]):
        return "draft"
    if m:
        return m[-1]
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

    if suf == ".json":
        try:
            json.loads(txt)
        except json.JSONDecodeError:
            return "parse_error", txt, []
        lines = txt.splitlines()
        step = 20
        for start in range(0, len(lines), step):
            seg = "\n".join(lines[start : start + step]).strip()
            if seg:
                chunks.append({"locator": f"line={start + 1}-{min(start + step, len(lines))}", "text": seg, "verbatim_text": seg})
        return "readable", txt, chunks

    if suf == ".jsonl":
        for idx, line in enumerate(txt.splitlines(), 1):
            if line.strip():
                try:
                    json.loads(line)
                except json.JSONDecodeError:
                    return "parse_error", txt, []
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


def _norm_date(s: str) -> str:
    m = re.match(r"((?:19|20)\d{2})[-/](\d{1,2})[-/](\d{1,2})", (s or "").strip())
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    ym = re.search(r"\b((?:19|20)\d{2})\b", s or "")
    return f"{ym.group(1)}-00-00" if ym else ""


def _ver_rank(vtag: str) -> tuple[int, int]:
    m = re.match(r"^v?(\d+)(?:\.(\d+))?$", (vtag or "").lower())
    if m:
        return (int(m.group(1)), int(m.group(2) or 0))
    if vtag in ("erratum", "corrigendum", "amended", "amendment", "final", "published"):
        return (999, 0)
    return (0, 0)


def analyze_supersession(text: str, rel_path: str = "") -> dict[str, Any]:
    targets = [t.strip() for t in SUPERSEDES_RE.findall(text)]
    eff_m = EFFECTIVE_DATE_RE.search(text)
    eff_date = _norm_date(eff_m.group(1)) if eff_m else _norm_date(rel_path)
    is_dep = bool(DEPRECATED_DOC_RE.search(text))
    is_draft = bool(DRAFT_DOC_RE.search(text) or re.search(r"(?:^|[_\-. ])draft(?:$|[_\-. ])", Path(rel_path).stem, re.I))
    is_erratum = bool(ERRATUM_DOC_RE.search(text) or re.search(r"(?:^|[_\-. ])(erratum|corrigendum|amendment)(?:$|[_\-. ])", Path(rel_path).stem, re.I))
    is_preprint = bool(PREPRINT_DOC_RE.search(text) or re.search(r"(?:^|[_\-. ])preprint(?:$|[_\-. ])", Path(rel_path).stem, re.I))
    return {
        "supersedes_targets": targets,
        "effective_date": eff_date,
        "is_deprecated": is_dep,
        "is_draft": is_draft,
        "is_erratum": is_erratum,
        "is_preprint": is_preprint,
        "is_approved": (bool(APPROVED_DOC_RE.search(text)) or is_erratum) and not is_dep and not is_draft,
    }


def _extract_num_units(text: str) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    for m in NUM_UNIT_VAL_RE.finditer(text):
        if m.group(1) is not None:
            u = re.sub(r"\s+", "", (m.group(2) or "").lower().lstrip("°"))
            if u == "hours":
                u = "hour"
            out.append((float(m.group(1)), u))
        elif m.group(3) is not None:
            out.append((float(m.group(3)), "ph"))
    return out


def _text_polarity(text: str) -> int:
    pos = bool(re.search(r"\b(increas(?:e|ed|es|ing)|higher|elevat(?:e|ed)|improv(?:e|ed))\b|提高|升高|增加|改善", text, re.I))
    neg = bool(re.search(r"\b(decreas(?:e|ed|es|ing)|reduc(?:e|ed|es|ing)|lower(?:ed)?|declin(?:e|ed))\b|降低|减少|下降", text, re.I))
    if pos and not neg:
        return 1
    if neg and not pos:
        return -1
    return 0


def detect_cross_passage_conflict(top_passages: list[dict[str, Any]], conflict_family_paths: set[str], qtext: str) -> bool:
    if any(tp["source_file"] in conflict_family_paths for tp in top_passages[:4]):
        return True
    active: list[dict[str, Any]] = []
    seen_sha: set[str] = set()
    for tp in top_passages[:4]:
        if tp["sha256_prefix"] not in seen_sha:
            seen_sha.add(tp["sha256_prefix"])
            active.append(tp)
    if len(active) < 2:
        return False
    q_toks = tokenize_base_concepts(qtext)
    for i in range(len(active)):
        for j in range(i + 1, len(active)):
            a, b = active[i], active[j]
            if a["source_file"] == b["source_file"]:
                continue
            a_toks = set(tokenize(a.get("full_text", a["excerpt"])))
            b_toks = set(tokenize(b.get("full_text", b["excerpt"])))
            shared_q = {t for t in q_toks if concept_hit(t, a_toks) and concept_hit(t, b_toks)}
            if not shared_q:
                continue
            a_ids = set(BRIDGE_ID_RE.findall(a["excerpt"]))
            b_ids = set(BRIDGE_ID_RE.findall(b["excerpt"]))
            if a_ids and b_ids and not (a_ids & b_ids):
                continue
            a_nums = _extract_num_units(a["excerpt"])
            b_nums = _extract_num_units(b["excerpt"])
            asks_time = any(k in qtext.lower() for k in ("time", "dwell", "duration", "hour", "保温", "时间", "多久"))
            for av, au in a_nums:
                for bv, bu in b_nums:
                    if au == bu and abs(av - bv) > 1e-6:
                        if au in ("h", "hour", "min") and not asks_time:
                            continue
                        return True
            ap, bp = _text_polarity(a["excerpt"]), _text_polarity(b["excerpt"])
            if ap and bp and ap != bp:
                return True
    return False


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
        sup_info = analyze_supersession(full_txt, rel) if read_status == "readable" else {"supersedes_targets": [], "effective_date": "", "is_deprecated": False, "is_draft": False, "is_erratum": False, "is_preprint": False, "is_approved": False}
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
        superseding_mems = [
            m for m in mems
            if not m.get("is_draft") and (
                m["supersedes_targets"]
                or (m["is_approved"] and any(o["is_deprecated"] or o.get("is_preprint") for o in mems))
                or (m.get("is_erratum") and any(o["sha256_prefix"] != m["sha256_prefix"] and (m["effective_date"] > o["effective_date"] or _ver_rank(m["version_tag"]) > _ver_rank(o["version_tag"])) for o in mems))
            )
        ]
        if superseding_mems:
            canon = sorted(superseding_mems, key=lambda m: (m["effective_date"], _ver_rank(m["version_tag"]), -len(m["path"])), reverse=True)[0]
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
            if ch["locator"] == "row=1" and ch["source_file"].endswith((".csv", ".tsv")):
                sc = round(sc * 0.55, 4)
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
                "_full_text": ch["text"],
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
                sc2 = score_bm25(hop2_query, docs_tokens, idx, idf, avg_dl) + 5.0
                if ch["locator"] == "row=1" and ch["source_file"].endswith((".csv", ".tsv")):
                    sc2 *= 0.4
                if sc2 > 0:
                    hop2_scored.append((round(sc2, 4), ch))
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
                    top_passages.insert(min(1, len(top_passages)), {
                        "score": best2_sc,
                        "source_file": best2_ch["source_file"],
                        "version_tag": best2_ch["version_tag"],
                        "sha256_prefix": best2_ch["sha256_prefix"],
                        "locator": best2_ch["locator"],
                        "excerpt": best2_ch["verbatim_text"][:400],
                        "_full_text": best2_ch["text"],
                    })

        # Evaluate coverage & suggested answer status using base concepts + bilingual equivalents
        q_concepts = tokenize_base_concepts(qtext)
        all_doc_toks: set[str] = set()
        for tp in top_passages[:6]:
            all_doc_toks.update(tokenize(tp.get("_full_text", tp["excerpt"])))
            all_doc_toks.update(tokenize_base_concepts(tp.get("_full_text", tp["excerpt"])))
        for ch in multi_hop_chains:
            for hop_k in ("hop1", "hop2"):
                ex = ch.get(hop_k, {}).get("excerpt", "")
                if ex:
                    all_doc_toks.update(tokenize(ex))
                    all_doc_toks.update(tokenize_base_concepts(ex))
        combined_cov = {c for c in q_concepts if concept_hit(c, all_doc_toks)}
        cov_ratio = len(combined_cov) / max(len(q_concepts), 1)
        if multi_hop_chains and cov_ratio >= 0.30:
            # Verify hop2 adds query-relevant content beyond hop1 bridge
            h1_ids = {c for c in q_concepts if concept_hit(c, set(tokenize(multi_hop_chains[0]["hop1"]["excerpt"])))}
            h2_cov = {c for c in q_concepts if concept_hit(c, set(tokenize(multi_hop_chains[0]["hop2"]["excerpt"])))}
            if h1_ids and (h2_cov - h1_ids):
                cov_ratio = max(cov_ratio, 0.50)

        # Check unreadable file hit
        unreadable_hit = None
        for ur in unreadable_recs:
            u_toks = set(tokenize(Path(ur["path"]).stem))
            if u_toks & q_unique:
                unreadable_hit = ur
                break

        # Check conflict across top passages (both conflict_family_paths and cross-file value/polarity conflict)
        top_conflict = detect_cross_passage_conflict(top_passages, conflict_family_paths, qtext)
        # Strip internal _full_text before emitting
        for tp in top_passages:
            tp.pop("_full_text", None)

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
                cl_cov = sum(1 for c in cl_toks if concept_hit(c, all_doc_toks)) / len(cl_toks)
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
