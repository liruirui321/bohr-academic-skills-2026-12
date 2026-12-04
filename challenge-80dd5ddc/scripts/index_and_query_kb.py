#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) research KB indexer, version/duplicate detector,
and BM25-like passage retriever for challenge-80dd5ddc.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

VERSION_RE = re.compile(r"(?:^|[_\-. ])(v\d+(?:\.\d+)?|draft|final|rev\d+|amended|superseded)(?:$|[_\-. ])", re.I)
STEM_STRIP_RE = re.compile(r"[_\-. ]+(?:v\d+(?:\.\d+)?|draft|final|rev\d+|amended|superseded|copy|\(\d+\))$", re.I)
TOKEN_RE = re.compile(r"[a-z0-9\u4e00-\u9fff]+")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall((text or "").lower())


def infer_version_tag(path: str) -> str:
    m = VERSION_RE.findall(Path(path).stem)
    return m[-1].lower() if m else "unversioned"


def infer_family_key(path: str) -> str:
    stem = Path(path).stem
    cleaned = STEM_STRIP_RE.sub("", stem)
    return re.sub(r"[\s_\-]+", "_", cleaned.lower()).strip("_")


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
        pdftotext = shutil.which("pdftotext")
        if not pdftotext:
            return "parse_error", "", []
        proc = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, timeout=20, check=False)
        txt = proc.stdout
        if len(re.sub(r"\s+", "", txt)) < 40:
            return "needs_ocr", txt, []
        pages = txt.split("\f")
        chunks = []
        for pno, ptxt in enumerate(pages, 1):
            if ptxt.strip():
                chunks.append({"locator": f"page={pno}", "text": ptxt.strip()})
        return "readable", txt, chunks
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "unreadable_permission", "", []
    lines = txt.splitlines()
    chunks = []
    step = 20
    for start in range(0, len(lines), step):
        seg = "\n".join(lines[start : start + step]).strip()
        if seg:
            chunks.append({"locator": f"line={start + 1}-{min(start + step, len(lines))}", "text": seg})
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


def index_and_query(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    inventory: list[dict[str, Any]] = []
    hash_groups: dict[str, list[str]] = defaultdict(list)
    family_groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    all_chunks: list[dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        try:
            sha = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
        except OSError:
            sha = "unreadable"
        read_status, _, chunks = read_text_with_status(p)
        vtag = infer_version_tag(rel)
        fkey = infer_family_key(rel)
        rec = {
            "path": rel,
            "file_type": p.suffix.lower().lstrip(".") or "unknown",
            "size_bytes": p.stat().st_size,
            "sha256_prefix": sha,
            "read_status": read_status,
            "version_tag": vtag,
            "family_key": fkey,
        }
        inventory.append(rec)
        if sha != "unreadable":
            hash_groups[sha].append(rel)
        if rel not in ("case.json", "task.md"):
            family_groups[fkey].append({"path": rel, "version_tag": vtag, "sha256_prefix": sha})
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
    version_families = [
        {"family_key": fk, "members": mems}
        for fk, mems in family_groups.items()
        if len({m["sha256_prefix"] for m in mems}) > 1
    ]

    # Build BM25 index over chunks
    docs_tokens = [tokenize(c["text"]) for c in all_chunks]
    n_docs = len(docs_tokens)
    avg_dl = sum(len(t) for t in docs_tokens) / max(n_docs, 1)
    df: Counter[str] = Counter()
    for toks in docs_tokens:
        for t in set(toks):
            df[t] += 1
    idf = {t: math.log((n_docs - freq + 0.5) / (freq + 0.5) + 1.0) for t, freq in df.items()}

    questions = extract_questions(case_data)
    retrieved_candidates: list[dict[str, Any]] = []
    for q in questions:
        qtok = tokenize(q["question"])
        scored = []
        for idx, ch in enumerate(all_chunks):
            sc = score_bm25(qtok, docs_tokens, idx, idf, avg_dl)
            if sc > 0:
                scored.append((sc, ch))
        scored.sort(key=lambda x: x[0], reverse=True)
        retrieved_candidates.append({
            "question_id": q["question_id"],
            "question": q["question"],
            "top_passages": [
                {
                    "score": sc,
                    "source_file": ch["source_file"],
                    "version_tag": ch["version_tag"],
                    "sha256_prefix": ch["sha256_prefix"],
                    "locator": ch["locator"],
                    "excerpt": ch["text"][:400],
                }
                for sc, ch in scored[:5]
            ],
        })

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_text[:600],
        "kb_boundary": "local_authorized_files_only",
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
    print(json.dumps({"case_id": idx_data["case_id"], "files": len(idx_data["file_inventory"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
