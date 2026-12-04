#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) source metadata, paragraph, and sentence-span
indexer for product-arena-09-0e8befd4 (Reading 14: Nanopublication).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u4e00-\u9fff])")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def split_sentences(text: str) -> list[str]:
    parts = [norm_ws(p) for p in SENT_SPLIT_RE.split(text) if norm_ws(p)]
    return parts if parts else ([norm_ws(text)] if norm_ws(text) else [])


def parse_input_file(path: Path, case_data: dict[str, Any]) -> dict[str, Any]:
    sid = path.stem
    suf = path.suffix.lower()
    paragraphs: list[dict[str, Any]] = []
    meta: dict[str, Any] = {
        "source_id": sid,
        "title": case_data.get("title") or sid,
        "authors": case_data.get("authors") if isinstance(case_data.get("authors"), list) else [],
        "year": case_data.get("year") or "unreported",
        "doi": case_data.get("doi") or "unreported",
        "version": case_data.get("version") or "1.0",
        "source_hash": sha256_file(path),
        "has_pdf_pages": False,
        "encrypted": False,
        "needs_ocr_pages": [],
    }

    if suf == ".pdf":
        meta["has_pdf_pages"] = True
        pdfinfo = shutil.which("pdfinfo")
        pdftotext = shutil.which("pdftotext")
        if pdfinfo:
            pr = subprocess.run([pdfinfo, str(path)], capture_output=True, text=True, check=False)
            if "encrypted: yes" in pr.stdout.lower() or "password" in (pr.stderr or "").lower():
                meta["encrypted"] = True
        if not meta["encrypted"] and pdftotext:
            pr = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, check=False)
            if pr.returncode == 0:
                for pg_i, pg_txt in enumerate(pr.stdout.split("\f"), start=1):
                    if len(re.sub(r"\s+", "", pg_txt)) < 40 and pg_txt.strip() == "":
                        continue
                    if len(re.sub(r"\s+", "", pg_txt)) < 40:
                        meta["needs_ocr_pages"].append(pg_i)
                    for b_i, chunk in enumerate(re.split(r"\n\s*\n", pg_txt), start=1):
                        t = norm_ws(chunk)
                        if t:
                            paragraphs.append({"paragraph_id": f"{sid}-p{pg_i}-b{b_i}", "section": f"page_{pg_i}", "page": pg_i, "text": t})
        if not paragraphs and not meta["encrypted"]:
            if b"/Encrypt" in path.read_bytes():
                meta["encrypted"] = True
            else:
                meta["needs_ocr_pages"].append(1)

    elif suf in (".md", ".txt"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        sec = "Body"
        buf: list[str] = []
        idx = 0

        def flush() -> None:
            nonlocal idx
            t = norm_ws(" ".join(buf))
            buf.clear()
            if t:
                idx += 1
                paragraphs.append({"paragraph_id": f"{sid}-p{idx}", "section": sec, "page": None, "text": t})

        for line in raw.splitlines():
            s = line.strip()
            if not s:
                flush()
                continue
            if s.startswith("#"):
                flush()
                hd = s.lstrip("#").strip()
                if s.startswith("# ") and meta["title"] == sid:
                    meta["title"] = hd
                sec = hd or sec
                continue
            buf.append(s)
        flush()

    elif suf == ".xml":
        root = ET.parse(path).getroot()
        for el in root.iter():
            lt = local_tag(el.tag)
            if lt == "article-title" and meta["title"] == sid:
                meta["title"] = norm_ws("".join(el.itertext()))
            elif lt == "article-id" and el.attrib.get("pub-id-type") == "doi":
                meta["doi"] = norm_ws("".join(el.itertext()))
            elif lt == "year" and meta["year"] == "unreported":
                meta["year"] = norm_ws("".join(el.itertext()))
            elif lt == "p":
                t = norm_ws("".join(el.itertext()))
                if t:
                    pid = el.attrib.get("id") or f"{sid}-p{len(paragraphs) + 1}"
                    paragraphs.append({"paragraph_id": pid, "section": "Body", "page": None, "text": t})

    elif suf == ".json":
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict):
            meta["title"] = str(data.get("title") or meta["title"])
            meta["doi"] = str(data.get("doi") or meta["doi"])
            meta["year"] = str(data.get("year") or meta["year"])
            if isinstance(data.get("authors"), list):
                meta["authors"] = data["authors"]
            items = data.get("paragraphs") or data.get("sections") or data.get("blocks") or []
            for idx, it in enumerate(items, start=1):
                if isinstance(it, dict):
                    t = norm_ws(str(it.get("text") or it.get("content") or ""))
                    pid = str(it.get("paragraph_id") or it.get("id") or f"{sid}-p{idx}")
                    sec = str(it.get("section") or it.get("heading") or "Body")
                    if t:
                        paragraphs.append({"paragraph_id": pid, "section": sec, "page": None, "text": t})

    sentences: list[dict[str, Any]] = []
    for p in paragraphs:
        for s_i, st in enumerate(split_sentences(p["text"]), start=1):
            sentences.append(
                {
                    "sentence_id": f"{p['paragraph_id']}-s{s_i}",
                    "source_id": sid,
                    "paragraph_id": p["paragraph_id"],
                    "section": p["section"],
                    "page": p["page"],
                    "text": st,
                }
            )

    return {"metadata": meta, "paragraphs": paragraphs, "sentences": sentences}


def inspect_input_dir(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    sources: list[dict[str, Any]] = []
    for fpath in sorted(input_dir.iterdir()):
        if not fpath.is_file() or fpath.name in ("case.json", "task.md") or fpath.name.startswith("."):
            continue
        if fpath.suffix.lower() in (".pdf", ".md", ".txt", ".xml", ".json"):
            sources.append(parse_input_file(fpath, case_data))

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_md[:2000],
        "sources": sources,
    }


def render_markdown(idx: dict[str, Any]) -> str:
    lines = [f"# Nanopublication Source Index (`case_id`: `{idx.get('case_id', '')}`)", ""]
    for src in idx.get("sources", []):
        m = src["metadata"]
        lines.append(f"## `{m['source_id']}` — {m['title']} (DOI: `{m['doi']}`, Year: `{m['year']}`)")
        for s in src.get("sentences", [])[:120]:
            pg = f"p.{s['page']} " if s.get("page") is not None else ""
            lines.append(f"- **[{s['sentence_id']}]** ({pg}{s['section']}): {s['text']}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect source documents for Nanopublication extraction.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    idx = inspect_input_dir(args.input_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(idx), encoding="utf-8")
    print(json.dumps({"case_id": idx["case_id"], "sources": len(idx["sources"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
