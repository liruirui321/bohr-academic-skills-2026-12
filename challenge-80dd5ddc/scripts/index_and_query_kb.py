#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research KB indexer, multi-format parser,
duplicate/alias & version-conflict analyzer, and CJK+EN BM25 passage retriever
for challenge-80dd5ddc (v2.0.0).
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import io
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
    r"(?:^|[_\-. ])(v\d+(?:\.\d+)?|draft|final|rev\d+|amended|superseded|revised|updated|初稿|终稿|修订版|修改版)(?:$|[_\-. ])",
    re.I,
)
STEM_STRIP_RE = re.compile(
    r"[_\-. ]+(?:v\d+(?:\.\d+)?|draft|final|rev\d+|amended|superseded|revised|updated|copy|alias|dup|副本|备份|初稿|终稿|修订版|修改版|\(\d+\))$",
    re.I,
)
ASCII_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
CJK_SPAN_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]+")
HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$")
NUM_CONTEXT_RE = re.compile(r"([^\n.;。；]{0,28}?\b\d+(?:[.,]\d+)?(?:\s*(?:%|℃|°c|c|k|kg|g|mg|ml|l|mm|cm|m|nm|hz|khz|mhz|ghz|ms|s|min|h|days?|years?|次|条|例|篇|个|元|倍))?[^\n.;。；]{0,20})", re.I)

STOPWORDS = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "what", "which", "who", "whom", "whose", "where", "when", "why", "how",
    "in", "on", "at", "to", "for", "of", "from", "by", "with", "about",
    "as", "into", "like", "through", "after", "over", "between", "out",
    "against", "during", "without", "before", "under", "around", "among",
    "and", "or", "but", "if", "then", "else", "that", "this", "these", "those",
    "do", "does", "did", "can", "could", "will", "would", "should", "may", "might",
    "的", "了", "在", "是", "有", "和", "与", "或", "及", "对", "为", "中",
    "什么", "多少", "哪些", "哪个", "如何", "是否", "请问", "根据", "材料", "知识库",
})

TEXT_LIKE_EXTS = {
    ".md", ".txt", ".yaml", ".yml", ".json", ".jsonl", ".csv", ".tsv",
    ".rst", ".tex", ".bib", ".ini", ".cfg", ".xml", ".html", ".htm", ".py",
}


def tokenize(text: str) -> list[str]:
    """Tokenize ASCII/alphanumeric words + CJK unigrams and overlapping bigrams."""
    low = (text or "").lower()
    tokens: list[str] = []
    for m in ASCII_TOKEN_RE.finditer(low):
        tok = m.group(0)
        tokens.append(tok)
        if "." in tok:
            tokens.extend(p for p in tok.split(".") if p)
    for m in CJK_SPAN_RE.finditer(low):
        span = m.group(0)
        for ch in span:
            tokens.append(ch)
        for i in range(len(span) - 1):
            tokens.append(span[i : i + 2])
    return tokens


def extract_key_terms(text: str) -> list[str]:
    """Extract distinguishing terms (ASCII words >=2 chars and CJK bigrams/chars) for abstention diagnostics."""
    low = (text or "").lower()
    terms: list[str] = []
    seen: set[str] = set()
    for m in ASCII_TOKEN_RE.finditer(low):
        tok = m.group(0)
        if tok not in STOPWORDS and (len(tok) >= 2 or tok.isdigit()):
            if tok not in seen:
                seen.add(tok)
                terms.append(tok)
    for m in CJK_SPAN_RE.finditer(low):
        span = m.group(0)
        # Filter out trailing/leading stop characters only when checking bigrams/unigrams
        if len(span) >= 2:
            for i in range(len(span) - 1):
                bg = span[i : i + 2]
                if bg not in STOPWORDS and bg not in seen:
                    seen.add(bg)
                    terms.append(bg)
        elif span not in STOPWORDS and span not in seen:
            seen.add(span)
            terms.append(span)
    return terms


def discover_input_dir(explicit: str | None, explicit_case_json: str | None = None) -> Path | None:
    if explicit:
        return Path(explicit)
    if explicit_case_json:
        cp = Path(explicit_case_json)
        if cp.exists():
            return cp.parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            return cand
    return None


def discover_case_json(explicit: str | None, input_dir: Path | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() else None
    candidates: list[Path] = []
    if input_dir is not None:
        candidates.append(input_dir / "case.json")
    candidates.extend([
        Path("/input/case.json"),
        Path("/app/input/case.json"),
        Path.cwd() / "input" / "case.json",
        Path.cwd() / "case.json",
    ])
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    if input_dir is not None and input_dir.exists():
        for c in sorted(input_dir.glob("case*.json")):
            if c.is_file():
                return c
    return None


def default_out_path() -> Path:
    return Path("/app/work/kb_index.json") if Path("/app").exists() else Path("./kb_index.json")


def infer_version_tag(path: str) -> str:
    m = VERSION_RE.findall(Path(path).stem)
    return m[-1].lower() if m else "unversioned"


def infer_family_key(path: str) -> str:
    stem = Path(path).stem
    cleaned = STEM_STRIP_RE.sub("", stem)
    # Apply twice in case of stacked suffixes like _v2_copy
    cleaned = STEM_STRIP_RE.sub("", cleaned)
    key = re.sub(r"[\s_\-]+", "_", cleaned.lower()).strip("_")
    return key or stem.lower()


def version_sort_key(tag: str) -> tuple[int, str]:
    t = tag.lower()
    if t in ("draft", "初稿", "old"):
        return (0, t)
    m = re.match(r"^(?:v|rev)(\d+(?:\.\d+)?)$", t)
    if m:
        return (1, f"{float(m.group(1)):010.3f}")
    if t in ("unversioned",):
        return (2, t)
    if t in ("revised", "amended", "updated", "修订版", "修改版"):
        return (3, t)
    if t in ("final", "终稿"):
        return (4, t)
    if t in ("superseded",):
        return (-1, t)
    return (2, t)


def _chunk_markdown_or_text(txt: str, max_lines: int = 24) -> list[dict[str, Any]]:
    lines = txt.splitlines()
    chunks: list[dict[str, Any]] = []
    current_heading = ""
    buf: list[tuple[int, str]] = []

    def flush() -> None:
        if not buf:
            return
        seg = "\n".join(line for _, line in buf).strip()
        if seg:
            s_ln, e_ln = buf[0][0], buf[-1][0]
            loc = f"section={current_heading}; line={s_ln}-{e_ln}" if current_heading else f"line={s_ln}-{e_ln}"
            chunks.append({"locator": loc, "text": seg})
        buf.clear()

    for idx, raw in enumerate(lines, 1):
        hm = HEADING_RE.match(raw)
        if hm:
            flush()
            current_heading = hm.group(2).strip()[:80]
            buf.append((idx, raw))
            continue
        if not raw.strip() and len(buf) >= 8:
            flush()
            continue
        buf.append((idx, raw))
        if len(buf) >= max_lines:
            flush()
    flush()
    return chunks


def _chunk_csv(txt: str, delimiter: str = ",", rows_per_chunk: int = 15) -> list[dict[str, Any]]:
    reader = list(csv.reader(io.StringIO(txt), delimiter=delimiter))
    if not reader:
        return []
    header = " | ".join(reader[0])
    chunks: list[dict[str, Any]] = []
    start_row = 2 if len(reader) > 1 else 1
    if len(reader) == 1:
        return [{"locator": "row=1-1", "text": header}]
    for i in range(1, len(reader), rows_per_chunk):
        batch = reader[i : i + rows_per_chunk]
        end_row = i + len(batch)
        lines = [f"HEADER: {header}"]
        for r_off, row in enumerate(batch, i + 1):
            lines.append(f"row {r_off}: " + " | ".join(row))
        chunks.append({"locator": f"row={i + 1}-{end_row}", "text": "\n".join(lines)})
    return chunks


def _parse_docx(path: Path) -> tuple[str, str, list[dict[str, Any]]]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                return "parse_error", "", []
            xml_bytes = zf.read("word/document.xml")
    except zipfile.BadZipFile:
        return "parse_error", "", []
    except OSError:
        return "unreadable_permission", "", []

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return "parse_error", "", []

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs: list[str] = []
    for p_el in root.iter(f"{{{ns['w']}}}p"):
        texts = [t_el.text for t_el in p_el.iter(f"{{{ns['w']}}}t") if t_el.text]
        line = "".join(texts).strip()
        if line:
            paragraphs.append(line)

    full_text = "\n".join(paragraphs)
    if not full_text.strip():
        return "empty", "", []

    chunks: list[dict[str, Any]] = []
    step = 12
    for i in range(0, len(paragraphs), step):
        seg = "\n".join(paragraphs[i : i + step]).strip()
        if seg:
            chunks.append({"locator": f"para={i + 1}-{min(i + step, len(paragraphs))}", "text": seg})
    return "readable", full_text, chunks


def _parse_pdf(path: Path) -> tuple[str, str, list[dict[str, Any]]]:
    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo:
        iproc = subprocess.run([pdfinfo, str(path)], capture_output=True, text=True, timeout=10, check=False)
        if re.search(r"Encrypted:\s*yes", iproc.stdout, re.I):
            return "encrypted", "", []

    pages: list[str] = []
    txt = ""
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, timeout=15, check=False)
        if proc.returncode == 0 and proc.stdout:
            txt = proc.stdout
            pages = txt.split("\f")

    if not re.sub(r"\s+", "", txt):
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(path))
            if doc.is_encrypted:
                return "encrypted", "", []
            pages = [page.get_text("text") for page in doc]
            txt = "\f".join(pages)
        except Exception:
            if not pdftotext:
                return "parse_error", "", []

    if len(re.sub(r"\s+", "", txt)) < 40:
        return "needs_ocr", txt, []

    chunks: list[dict[str, Any]] = []
    for pno, ptxt in enumerate(pages, 1):
        clean = ptxt.strip()
        if clean:
            chunks.append({"locator": f"page={pno}", "text": clean})
    return "readable", txt, chunks


def read_text_with_status(path: Path) -> tuple[str, str, list[dict[str, Any]]]:
    if not os.access(path, os.R_OK):
        return "unreadable_permission", "", []
    try:
        st_size = path.stat().st_size
    except OSError:
        return "unreadable_permission", "", []
    if st_size == 0:
        return "empty", "", []

    suf = path.suffix.lower()
    if suf == ".pdf":
        return _parse_pdf(path)
    if suf == ".docx":
        return _parse_docx(path)

    try:
        raw_bytes = path.read_bytes()
    except OSError:
        return "unreadable_permission", "", []

    if suf not in TEXT_LIKE_EXTS and b"\x00" in raw_bytes[:2048]:
        return "parse_error", "", []

    txt = raw_bytes.decode("utf-8", errors="replace")
    if not txt.strip():
        return "empty", "", []

    if suf == ".csv":
        return "readable", txt, _chunk_csv(txt, delimiter=",")
    if suf == ".tsv":
        return "readable", txt, _chunk_csv(txt, delimiter="\t")
    if suf in (".md", ".txt"):
        return "readable", txt, _chunk_markdown_or_text(txt)
    if suf in (".json", ".jsonl"):
        return "readable", txt, _chunk_markdown_or_text(txt, max_lines=20)
    return "readable", txt, _chunk_markdown_or_text(txt, max_lines=24)


def score_bm25(query_tokens: list[str], docs_tokens: list[list[str]], doc_idx: int, idf: dict[str, float], avg_dl: float) -> float:
    k1, b = 1.5, 0.75
    dtok = docs_tokens[doc_idx]
    if not dtok or not query_tokens:
        return 0.0
    tf = Counter(dtok)
    dl = len(dtok)
    score = 0.0
    for qt in query_tokens:
        f = tf.get(qt, 0)
        if f == 0:
            continue
        score += idf.get(qt, 0.0) * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / max(avg_dl, 1.0)))
    return round(score, 4)


def _extract_questions_from_obj(obj: Any, out: list[dict[str, str]]) -> None:
    if isinstance(obj, dict):
        raw_qs = obj.get("questions") or obj.get("queries") or obj.get("tasks") or []
        if isinstance(raw_qs, list):
            for i, q in enumerate(raw_qs, len(out) + 1):
                if isinstance(q, dict):
                    qtxt = str(q.get("question") or q.get("query") or q.get("prompt") or q.get("text") or "").strip()
                    if qtxt:
                        out.append({"question_id": str(q.get("question_id") or q.get("id") or f"Q-{i:03d}"), "question": qtxt})
                elif isinstance(q, str) and q.strip():
                    out.append({"question_id": f"Q-{i:03d}", "question": q.strip()})
        if not raw_qs and isinstance(obj.get("question"), str) and obj["question"].strip():
            out.append({"question_id": str(obj.get("question_id") or obj.get("id") or f"Q-{len(out) + 1:03d}"), "question": obj["question"].strip()})
    elif isinstance(obj, list):
        for item in obj:
            _extract_questions_from_obj(item, out)


def _extract_questions_from_text(text: str, out: list[dict[str, str]], require_marker: bool = True) -> None:
    in_q_section = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if HEADING_RE.match(line):
            in_q_section = bool(re.search(r"question|query|queries|问题|提问|检索任务", line, re.I))
            continue
        m = re.match(r"^(?:[-*]|\d+[.)]|Q[-_]?\d+[:.]?)\s+(.+)$", line, re.I)
        if m:
            cand = m.group(1).strip()
            if (in_q_section or cand.endswith(("?", "？")) or not require_marker) and len(cand) >= 6:
                out.append({"question_id": f"Q-{len(out) + 1:03d}", "question": cand})
        elif not require_marker and len(line) >= 6:
            out.append({"question_id": f"Q-{len(out) + 1:03d}", "question": line})


def discover_questions(case_data: dict[str, Any], task_text: str, input_dir: Path | None) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    _extract_questions_from_obj(case_data, found)

    scan_paths = sorted(input_dir.rglob("*")) if (input_dir is not None and input_dir.exists()) else []
    for p in scan_paths:
        if not p.is_file():
            continue
        low_name = p.name.lower()
        if low_name in ("case.json", "task.md"):
            continue
        if re.match(r"^(?:questions?|queries)", low_name):
            suf = p.suffix.lower()
            try:
                raw = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if suf == ".json":
                try:
                    _extract_questions_from_obj(json.loads(raw), found)
                except json.JSONDecodeError:
                    pass
            elif suf == ".jsonl":
                for ln in raw.splitlines():
                    if ln.strip():
                        try:
                            _extract_questions_from_obj(json.loads(ln), found)
                        except json.JSONDecodeError:
                            pass
            elif suf == ".csv":
                for row in csv.DictReader(io.StringIO(raw)):
                    qtxt = (row.get("question") or row.get("query") or row.get("prompt") or "").strip()
                    if qtxt:
                        qid = (row.get("question_id") or row.get("id") or f"Q-{len(found) + 1:03d}").strip()
                        found.append({"question_id": qid, "question": qtxt})
            elif suf in (".md", ".txt"):
                _extract_questions_from_text(raw, found, require_marker=False)

    if task_text and not found:
        _extract_questions_from_text(task_text, found, require_marker=True)

    deduped: list[dict[str, str]] = []
    seen_q: set[str] = set()
    for item in found:
        norm = re.sub(r"\s+", " ", item["question"]).strip()
        if norm and norm not in seen_q:
            seen_q.add(norm)
            deduped.append({"question_id": item["question_id"], "question": norm})
    return deduped


def _compute_version_diffs(members: list[dict[str, Any]], file_texts: dict[str, str]) -> dict[str, Any]:
    ordered = sorted(members, key=lambda m: (version_sort_key(m["version_tag"]), m["path"]))
    readable_distinct: list[dict[str, Any]] = []
    seen_sha: set[str] = set()
    for m in ordered:
        if m["sha256_prefix"] not in seen_sha and m["path"] in file_texts:
            seen_sha.add(m["sha256_prefix"])
            readable_distinct.append(m)

    numeric_diffs: list[dict[str, Any]] = []
    claim_diffs: list[dict[str, Any]] = []
    if len(readable_distinct) >= 2:
        for idx in range(len(readable_distinct) - 1):
            left = readable_distinct[idx]
            right = readable_distinct[idx + 1]
            lt_lines = [ln.strip() for ln in file_texts[left["path"]].splitlines() if ln.strip()]
            rt_lines = [ln.strip() for ln in file_texts[right["path"]].splitlines() if ln.strip()]

            l_nums = {m.group(1).strip() for ln in lt_lines for m in NUM_CONTEXT_RE.finditer(ln)}
            r_nums = {m.group(1).strip() for ln in rt_lines for m in NUM_CONTEXT_RE.finditer(ln)}
            only_left = sorted(l_nums - r_nums)[:6]
            only_right = sorted(r_nums - l_nums)[:6]
            if only_left or only_right:
                numeric_diffs.append({
                    "from_path": left["path"],
                    "from_version": left["version_tag"],
                    "to_path": right["path"],
                    "to_version": right["version_tag"],
                    "removed_or_older_values": only_left,
                    "added_or_newer_values": only_right,
                })

            sm = difflib.SequenceMatcher(None, lt_lines, rt_lines)
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag in ("replace", "delete", "insert") and len(claim_diffs) < 8:
                    claim_diffs.append({
                        "change_type": tag,
                        "from_path": left["path"],
                        "from_version": left["version_tag"],
                        "from_locator": f"line={i1 + 1}-{max(i1 + 1, i2)}",
                        "from_text": " / ".join(lt_lines[i1:i2])[:220],
                        "to_path": right["path"],
                        "to_version": right["version_tag"],
                        "to_locator": f"line={j1 + 1}-{max(j1 + 1, j2)}",
                        "to_text": " / ".join(rt_lines[j1:j2])[:220],
                    })

    return {
        "has_conflict": bool(numeric_diffs or claim_diffs),
        "numeric_diffs": numeric_diffs,
        "claim_diffs": claim_diffs,
    }


def index_and_query(input_dir: Path | None, case_json_path: Path | None = None) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json(None, input_dir)
    if input_dir is None and resolved_case is not None:
        input_dir = resolved_case.parent
    case_data: dict[str, Any] = {}
    if resolved_case and resolved_case.exists():
        try:
            loaded = json.loads(resolved_case.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
        except (json.JSONDecodeError, OSError):
            case_data = {}

    task_path = (input_dir / "task.md") if input_dir is not None else None
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if (task_path and task_path.exists()) else ""

    inventory: list[dict[str, Any]] = []
    hash_groups: dict[str, list[str]] = defaultdict(list)
    norm_text_groups: dict[str, list[str]] = defaultdict(list)
    family_groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    all_chunks: list[dict[str, Any]] = []
    file_texts: dict[str, str] = {}

    unreadable_or_restricted: list[dict[str, str]] = []
    needs_ocr: list[str] = []
    encrypted: list[str] = []
    empty_or_parse_error: list[dict[str, str]] = []

    kb_files = sorted(input_dir.rglob("*")) if (input_dir is not None and input_dir.exists()) else []
    for p in kb_files:
        if not p.is_file():
            continue
        assert input_dir is not None
        rel = p.relative_to(input_dir).as_posix()
        try:
            sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        except OSError:
            sha = "unreadable"
        read_status, full_txt, chunks = read_text_with_status(p)
        vtag = infer_version_tag(rel)
        fkey = infer_family_key(rel)
        try:
            size_bytes = p.stat().st_size
        except OSError:
            size_bytes = 0

        rec = {
            "path": rel,
            "file_type": p.suffix.lower().lstrip(".") or "unknown",
            "size_bytes": size_bytes,
            "sha256_prefix": sha,
            "read_status": read_status,
            "version_tag": vtag,
            "family_key": fkey,
        }
        inventory.append(rec)

        if read_status == "unreadable_permission":
            unreadable_or_restricted.append({"path": rel, "read_status": read_status, "reason": "OS read permission denied"})
        elif read_status == "needs_ocr":
            needs_ocr.append(rel)
        elif read_status == "encrypted":
            encrypted.append(rel)
        elif read_status in ("empty", "parse_error"):
            empty_or_parse_error.append({"path": rel, "read_status": read_status})

        if sha != "unreadable":
            hash_groups[sha].append(rel)
        if read_status == "readable" and full_txt:
            norm_digest = hashlib.sha256(re.sub(r"\s+", " ", full_txt).strip().encode("utf-8")).hexdigest()[:16]
            norm_text_groups[norm_digest].append(rel)

        if rel not in ("case.json", "task.md"):
            family_groups[fkey].append({"path": rel, "version_tag": vtag, "sha256_prefix": sha})
            if read_status == "readable" and full_txt:
                file_texts[rel] = full_txt
            for ch in chunks:
                all_chunks.append({
                    "source_file": rel,
                    "version_tag": vtag,
                    "sha256_prefix": sha,
                    "locator": ch["locator"],
                    "text": ch["text"],
                })

    dup_groups = [
        {"duplicate_group_id": f"DUP-{i:03d}", "sha256_prefix": sha, "paths": paths}
        for i, (sha, paths) in enumerate(((s, ps) for s, ps in hash_groups.items() if len(ps) > 1), 1)
    ]

    alias_equivalence_map: list[dict[str, Any]] = []
    seen_alias_sets: set[tuple[str, ...]] = set()
    for sha, paths in hash_groups.items():
        if len(paths) > 1:
            tkey = tuple(sorted(paths))
            seen_alias_sets.add(tkey)
            alias_equivalence_map.append({
                "canonical_path": paths[0],
                "aliases": paths[1:],
                "all_paths": paths,
                "sha256_prefix": sha,
                "equivalence_type": "exact_sha256",
            })
    for ndig, paths in norm_text_groups.items():
        if len(paths) > 1:
            tkey = tuple(sorted(paths))
            if tkey not in seen_alias_sets:
                alias_equivalence_map.append({
                    "canonical_path": paths[0],
                    "aliases": paths[1:],
                    "all_paths": paths,
                    "normalized_digest": ndig,
                    "equivalence_type": "normalized_text_alias",
                })

    version_families: list[dict[str, Any]] = []
    conflict_family_keys: set[str] = set()
    for fk, mems in family_groups.items():
        if len({m["sha256_prefix"] for m in mems}) > 1:
            diffs = _compute_version_diffs(mems, file_texts)
            if diffs["has_conflict"]:
                conflict_family_keys.add(fk)
            version_families.append({
                "family_key": fk,
                "members": mems,
                "has_conflict": diffs["has_conflict"],
                "numeric_diffs": diffs["numeric_diffs"],
                "claim_diffs": diffs["claim_diffs"],
            })

    # Build CJK+EN BM25 index over chunks
    docs_tokens = [tokenize(c["text"]) for c in all_chunks]
    n_docs = len(docs_tokens)
    avg_dl = sum(len(t) for t in docs_tokens) / max(n_docs, 1)
    df: Counter[str] = Counter()
    corpus_vocab: set[str] = set()
    for toks in docs_tokens:
        utoks = set(toks)
        corpus_vocab.update(utoks)
        for t in utoks:
            df[t] += 1
    idf = {t: math.log((n_docs - freq + 0.5) / (freq + 0.5) + 1.0) for t, freq in df.items()}

    questions = discover_questions(case_data, task_text, input_dir)
    retrieved_candidates: list[dict[str, Any]] = []
    for q in questions:
        qtok = tokenize(q["question"])
        key_terms = extract_key_terms(q["question"])
        present_terms = [t for t in key_terms if t in corpus_vocab]
        missing_terms = [t for t in key_terms if t not in corpus_vocab]
        coverage = round(len(present_terms) / max(len(key_terms), 1), 3) if key_terms else 0.0

        scored = []
        for idx, ch in enumerate(all_chunks):
            sc = score_bm25(qtok, docs_tokens, idx, idf, avg_dl)
            if sc > 0:
                scored.append((sc, ch))
        scored.sort(key=lambda x: x[0], reverse=True)
        top_passages = [
            {
                "score": sc,
                "source_file": ch["source_file"],
                "version_tag": ch["version_tag"],
                "sha256_prefix": ch["sha256_prefix"],
                "locator": ch["locator"],
                "excerpt": ch["text"][:450],
            }
            for sc, ch in scored[:5]
        ]

        top_score = top_passages[0]["score"] if top_passages else 0.0
        hit_families = {infer_family_key(tp["source_file"]) for tp in top_passages}
        hit_conflicts = sorted(hit_families & conflict_family_keys)

        # Unanswerable diagnostic: missing passages, low corpus key-term coverage, or weak score in multi-chunk KB
        likely_unanswerable = bool(
            not top_passages
            or (key_terms and coverage < 0.34)
            or (n_docs >= 6 and top_score < 0.5 and coverage < 0.6)
        )
        diag_reason = (
            "no_matching_passages_in_readable_kb"
            if not top_passages
            else (
                "key_query_terms_absent_or_weak_bm25"
                if likely_unanswerable
                else ("cross_version_conflict_present" if hit_conflicts else "grounded_candidates_found")
            )
        )

        retrieved_candidates.append({
            "question_id": q["question_id"],
            "question": q["question"],
            "top_score": top_score,
            "query_key_terms": key_terms,
            "missing_query_terms": missing_terms,
            "corpus_term_coverage": coverage,
            "likely_unanswerable_in_kb": likely_unanswerable,
            "cross_version_conflict_detected": bool(hit_conflicts),
            "conflicting_version_families": hit_conflicts,
            "diagnostic_reason": diag_reason,
            "top_passages": top_passages,
        })

    return {
        "case_id": str(case_data.get("case_id", "")),
        "case_json_found": bool(resolved_case and resolved_case.exists()),
        "input_dir": str(input_dir) if input_dir is not None else "",
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "kb_boundary": "local_authorized_files_only",
        "boundary_diagnostics": {
            "total_files": len(inventory),
            "readable_files": sum(1 for r in inventory if r["read_status"] == "readable"),
            "unreadable_or_restricted": unreadable_or_restricted,
            "needs_ocr": needs_ocr,
            "encrypted": encrypted,
            "empty_or_parse_error": empty_or_parse_error,
        },
        "file_inventory": inventory,
        "duplicate_groups": dup_groups,
        "alias_equivalence_map": alias_equivalence_map,
        "version_families": version_families,
        "retrieved_candidates": retrieved_candidates,
    }


def render_markdown(idx_data: dict[str, Any]) -> str:
    bd = idx_data.get("boundary_diagnostics", {})
    lines = [
        f"# Research KB Index & Retrieval — `{idx_data.get('case_id') or 'NO_CASE_ID'}`",
        "",
        f"- Files Inventoried: {bd.get('total_files', len(idx_data['file_inventory']))} (Readable: {bd.get('readable_files', 0)})",
        f"- Unreadable/Restricted: {len(bd.get('unreadable_or_restricted', []))} | Needs OCR: {len(bd.get('needs_ocr', []))} | Encrypted: {len(bd.get('encrypted', []))}",
        f"- Duplicate Groups: {len(idx_data['duplicate_groups'])} | Alias Maps: {len(idx_data.get('alias_equivalence_map', []))} | Multi-Version Families: {len(idx_data['version_families'])}",
        f"- Questions Indexed: {len(idx_data['retrieved_candidates'])}",
        "",
    ]
    for vf in idx_data.get("version_families", []):
        if vf.get("has_conflict"):
            lines.append(f"## Version Conflict: `{vf['family_key']}`")
            for nd in vf.get("numeric_diffs", []):
                lines.append(f"- `{nd['from_path']}` ({nd['from_version']}) vs `{nd['to_path']}` ({nd['to_version']}): older={nd['removed_or_older_values']} | newer={nd['added_or_newer_values']}")
            lines.append("")
    for rc in idx_data.get("retrieved_candidates", []):
        lines.append(f"## {rc['question_id']}: {rc['question']}")
        lines.append(f"- `likely_unanswerable_in_kb={rc['likely_unanswerable_in_kb']}` | `top_score={rc['top_score']}` | `missing_terms={rc['missing_query_terms']}`")
        for tp in rc.get("top_passages", [])[:3]:
            lines.append(f"  - [{tp['score']}] `{tp['source_file']}` ({tp['version_tag']}, {tp['locator']}): {tp['excerpt'][:140].replace(chr(10), ' ')}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Index research KB and retrieve grounded CJK+EN passages.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    input_dir = discover_input_dir(args.input_dir or None, args.case_json or None)
    case_json = discover_case_json(args.case_json or None, input_dir)
    out_path = Path(args.out) if args.out else default_out_path()

    idx_data = index_and_query(input_dir, case_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(idx_data, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown(idx_data), encoding="utf-8")
    print(json.dumps({
        "case_id": idx_data["case_id"],
        "files": len(idx_data["file_inventory"]),
        "questions": len(idx_data["retrieved_candidates"]),
        "out": str(out_path),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
