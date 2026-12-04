#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) paper structure, multi-column PDF layout,
heading skeleton, figure/table anchor, and bilingual terminology inspector
for product-arena-06-6d8cf72b (Reading 10: Structured Literature Notes).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

HEADING_RE = re.compile(
    r"^(?:"
    r"(?:abstract|introduction|background|related work|methods?|materials and methods|"
    r"experimental|results?|results and discussion|discussion|conclusions?|limitations?|"
    r"acknowledg(?:e)?ments?|references|appendix|"
    r"摘要|引言|前言|研究背景|方法|实验部分|结果|结果与讨论|讨论|结论|局限性|参考文献)\b"
    r"|(?:\d+(?:\.\d+){0,3}|[A-Z]\.\d+(?:\.\d+)*|[一二三四五六七八九十]+[、.])\s+\S+"
    r")",
    re.I,
)
ABBR_EN_RE = re.compile(r"\b([A-Z][a-zA-Z0-9\-]*(?:\s+(?:[A-Z][a-zA-Z0-9\-]*|of|and|for|in|on)){0,6})\s*\(([A-Z][A-Z0-9\-]{1,12})\)")
ABBR_ZH_RE = re.compile(r"([\u4e00-\u9fff]{2,14})\s*[（(]([A-Za-z][A-Za-z0-9\s\-]{1,30})[)）]")
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq\.?|图|表|式)\s*\d+[A-Za-z]?\b", re.I)
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules"}


def discover_input_dir(explicit: str = "", case_json: str = "") -> tuple[Path, bool]:
    """Return (input_dir, allow_recursive). Never rglob('.') over an arbitrary cwd."""
    if explicit:
        return Path(explicit), True
    if case_json and Path(case_json).exists():
        return Path(case_json).resolve().parent, True
    for c in (Path("/input"), Path("/app/input"), Path("input"), Path("materials")):
        if c.exists() and c.is_dir():
            return c, True
    return Path("."), False


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    if input_dir:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    return None


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def heading_level_of(title: str, default_level: int = 1) -> int:
    m = re.match(r"^(\d+(?:\.\d+)*)\b", title.strip())
    if m:
        return len(m.group(1).split("."))
    return default_level


def extract_bbox_pages(pdf_path: Path) -> list[tuple[int, str]] | None:
    """Use pdftotext -bbox-layout to reconstruct column-ordered text per page."""
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        return None
    proc = subprocess.run([pdftotext, "-bbox-layout", str(pdf_path), "-"], capture_output=True, text=True, check=False, timeout=30)
    if proc.returncode != 0 or "<page" not in proc.stdout:
        return None
    try:
        root = ET.fromstring(proc.stdout)
    except ET.ParseError:
        return None
    pages_out: list[tuple[int, str]] = []
    for pg_idx, page_el in enumerate(root.iter(), start=0):
        if local_tag(page_el.tag) != "page":
            continue
        pg_num = len(pages_out) + 1
        try:
            width = float(page_el.attrib.get("width", "600"))
        except ValueError:
            width = 600.0
        mid_x = width / 2.0
        blocks_meta: list[tuple[int, float, float, str]] = []
        for blk in page_el.iter():
            if local_tag(blk.tag) != "block":
                continue
            try:
                xmin = float(blk.attrib.get("xMin", "0"))
                xmax = float(blk.attrib.get("xMax", "0"))
                ymin = float(blk.attrib.get("yMin", "0"))
            except ValueError:
                xmin, xmax, ymin = 0.0, 0.0, 0.0
            words = [norm_ws("".join(w.itertext())) for w in blk.iter() if local_tag(w.tag) == "word"]
            btxt = norm_ws(" ".join(w for w in words if w))
            if not btxt:
                continue
            # Span across center -> full-width (col 0 before top/header or inline), left -> 1, right -> 2
            if xmin < mid_x - 20 and xmax > mid_x + 20:
                col = 0
            elif xmax <= mid_x + 25:
                col = 1
            else:
                col = 2
            blocks_meta.append((col, ymin, xmin, btxt))
        if not blocks_meta:
            pages_out.append((pg_num, ""))
            continue
        # Keep top full-width blocks first, then left column, then right column
        top_full = [b for b in blocks_meta if b[0] == 0 and b[1] < 220]
        left_col = [b for b in blocks_meta if b[0] == 1]
        right_col = [b for b in blocks_meta if b[0] == 2]
        bottom_full = [b for b in blocks_meta if b[0] == 0 and b[1] >= 220]
        ordered = sorted(top_full, key=lambda x: (x[1], x[2])) + sorted(left_col, key=lambda x: (x[1], x[2])) + sorted(right_col, key=lambda x: (x[1], x[2])) + sorted(bottom_full, key=lambda x: (x[1], x[2]))
        pages_out.append((pg_num, "\n\n".join(b[3] for b in ordered)))
    return pages_out if pages_out else None


def parse_pdf(pdf_path: Path, source_id: str) -> dict[str, Any]:
    pdfinfo = shutil.which("pdfinfo")
    pdftotext = shutil.which("pdftotext")
    encrypted = False
    page_count = 0
    title = pdf_path.stem

    if pdfinfo:
        p = subprocess.run([pdfinfo, str(pdf_path)], capture_output=True, text=True, check=False, timeout=20)
        if p.returncode == 0:
            for line in p.stdout.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    if k.strip() == "Pages":
                        try:
                            page_count = int(v.strip())
                        except ValueError:
                            pass
                    elif k.strip() == "Encrypted" and v.strip().lower().startswith("yes"):
                        encrypted = True
                    elif k.strip() == "Title" and v.strip():
                        title = v.strip()
        elif "encrypted" in (p.stderr or "").lower() or "password" in (p.stderr or "").lower():
            encrypted = True

    blocks: list[dict[str, Any]] = []
    needs_ocr_pages: list[int] = []
    encoding_issues: list[dict[str, Any]] = []

    if not encrypted:
        bbox_pages = extract_bbox_pages(pdf_path)
        pages_list: list[tuple[int, str]] = []
        if bbox_pages:
            pages_list = bbox_pages
        elif pdftotext:
            p = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, check=False, timeout=30)
            if p.returncode == 0:
                raw_pages = p.stdout.split("\f")
                pages_list = [(i + 1, pg) for i, pg in enumerate(raw_pages)]

        if pages_list:
            if page_count == 0:
                page_count = max(1, len([pg for _, pg in pages_list if pg.strip()]) or len(pages_list))
            cur_sec = "Front Matter"
            for pg_i, pg_txt in pages_list[:page_count]:
                non_ws = len(re.sub(r"\s+", "", pg_txt))
                if non_ws < 40:
                    needs_ocr_pages.append(pg_i)
                for b_i, chunk in enumerate(re.split(r"\n\s*\n", pg_txt), start=1):
                    t = norm_ws(chunk)
                    if not t:
                        continue
                    is_hd = len(t) <= 100 and bool(HEADING_RE.match(t))
                    if is_hd:
                        cur_sec = t
                    if CID_PUA_RE.search(t):
                        encoding_issues.append({"page": pg_i, "paragraph_id": f"{source_id}-p{pg_i}-b{b_i}", "sample": t[:80]})
                    blocks.append({
                        "paragraph_id": f"{source_id}-p{pg_i}-b{b_i}",
                        "section": cur_sec,
                        "page": pg_i,
                        "is_heading": is_hd,
                        "heading_level": heading_level_of(t) if is_hd else 0,
                        "text": t,
                    })

    if not blocks and not encrypted:
        raw = pdf_path.read_bytes()
        if b"/Encrypt" in raw:
            encrypted = True
        else:
            needs_ocr_pages = list(range(1, max(1, page_count) + 1))

    return {
        "source_id": source_id,
        "title": title,
        "authors": [],
        "doi": None,
        "has_pdf_pages": True,
        "page_count": page_count,
        "encrypted": encrypted,
        "needs_ocr_pages": needs_ocr_pages,
        "encoding_issues": encoding_issues,
        "blocks": blocks,
    }


def parse_docx(path: Path, source_id: str) -> dict[str, Any]:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    blocks: list[dict[str, Any]] = []
    cur_sec = "Body"
    title = path.stem
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            idx = 0
            for p in root.findall(f".//{w_ns}p"):
                txt = norm_ws("".join((t.text or "") for t in p.findall(f".//{w_ns}t")))
                if not txt:
                    continue
                idx += 1
                pstyle = ""
                ps_el = p.find(f".//{w_ns}pStyle")
                if ps_el is not None:
                    pstyle = ps_el.attrib.get(f"{w_ns}val", "")
                is_hd = "heading" in pstyle.lower() or "title" in pstyle.lower() or (len(txt) <= 100 and bool(HEADING_RE.match(txt)))
                if is_hd:
                    if title == path.stem:
                        title = txt
                    cur_sec = txt
                blocks.append({
                    "paragraph_id": f"{source_id}-p{idx}",
                    "section": cur_sec,
                    "page": None,
                    "is_heading": is_hd,
                    "heading_level": heading_level_of(txt) if is_hd else 0,
                    "text": txt,
                })
    return {
        "source_id": source_id, "title": title, "authors": [], "doi": None,
        "has_pdf_pages": False, "page_count": 0, "encrypted": False,
        "needs_ocr_pages": [], "encoding_issues": [], "blocks": blocks,
    }


def parse_markdown_or_text(path: Path, source_id: str) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    return parse_markdown_text(raw, source_id, path.stem)


def parse_markdown_text(raw: str, source_id: str, default_title: str = "Document") -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []
    cur_sec = "Body"
    title = default_title
    buf: list[str] = []
    idx = 0

    def flush() -> None:
        nonlocal idx
        txt = norm_ws(" ".join(buf))
        buf.clear()
        if txt:
            idx += 1
            is_hd = len(txt) <= 100 and bool(HEADING_RE.match(txt))
            blocks.append({
                "paragraph_id": f"{source_id}-p{idx}",
                "section": cur_sec,
                "page": None,
                "is_heading": is_hd,
                "heading_level": heading_level_of(txt) if is_hd else 0,
                "text": txt,
            })

    for line in raw.splitlines():
        s = line.strip()
        if not s:
            flush()
            continue
        if s.startswith("#"):
            flush()
            lvl = len(s) - len(s.lstrip("#"))
            hd = s.lstrip("#").strip()
            if lvl == 1 and title == default_title:
                title = hd
            cur_sec = hd or cur_sec
            idx += 1
            blocks.append({
                "paragraph_id": f"{source_id}-h{idx}",
                "section": cur_sec,
                "page": None,
                "is_heading": True,
                "heading_level": lvl,
                "text": cur_sec,
            })
            continue
        buf.append(s)
    flush()

    return {
        "source_id": source_id, "title": title, "authors": [], "doi": None,
        "has_pdf_pages": False, "page_count": 0, "encrypted": False,
        "needs_ocr_pages": [], "encoding_issues": [], "blocks": blocks,
    }


def parse_json_or_xml(path: Path, source_id: str) -> dict[str, Any]:
    if path.suffix.lower() == ".xml":
        root = ET.parse(path).getroot()
        title = path.stem
        doi = None
        authors: list[str] = []
        blocks: list[dict[str, Any]] = []
        for el in root.iter():
            lt = local_tag(el.tag)
            if lt == "article-title" and title == path.stem:
                title = norm_ws("".join(el.itertext()))
            elif lt == "article-id" and el.attrib.get("pub-id-type") == "doi" and not doi:
                doi = norm_ws("".join(el.itertext()))
        counter = [0]

        def walk(node: ET.Element, sec: str, lvl: int) -> None:
            cur_sec = sec
            for ch in node:
                lt = local_tag(ch.tag)
                if lt == "title" and local_tag(node.tag) in ("sec", "abstract"):
                    t = norm_ws("".join(ch.itertext()))
                    if t:
                        cur_sec = t
                        counter[0] += 1
                        blocks.append({
                            "paragraph_id": f"{source_id}-h{counter[0]}",
                            "section": cur_sec, "page": None, "is_heading": True,
                            "heading_level": lvl, "text": cur_sec,
                        })
                elif lt == "p":
                    t = norm_ws("".join(ch.itertext()))
                    if t:
                        counter[0] += 1
                        pid = ch.attrib.get("id") or f"{source_id}-p{counter[0]}"
                        blocks.append({
                            "paragraph_id": pid, "section": cur_sec, "page": None,
                            "is_heading": False, "heading_level": 0, "text": t,
                        })
                elif lt in ("sec", "abstract", "body", "back"):
                    next_sec = "Abstract" if lt == "abstract" else cur_sec
                    walk(ch, next_sec, lvl + (1 if lt == "sec" else 0))

        walk(root, "Body", 1)
        return {
            "source_id": source_id, "title": title, "authors": authors, "doi": doi,
            "has_pdf_pages": False, "page_count": 0, "encrypted": False,
            "needs_ocr_pages": [], "encoding_issues": [], "blocks": blocks,
        }

    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    title = str(data.get("title") or path.stem) if isinstance(data, dict) else path.stem
    doi = data.get("doi") if isinstance(data, dict) else None
    authors = data.get("authors", []) if isinstance(data, dict) else []
    has_pdf = bool(data.get("has_pdf_pages", False)) if isinstance(data, dict) else False
    blocks: list[dict[str, Any]] = []
    if isinstance(data, dict):
        items = data.get("sections") or data.get("paragraphs") or data.get("blocks") or []
        seen_secs: set[str] = set()
        for idx, it in enumerate(items, start=1):
            if isinstance(it, dict):
                sec = str(it.get("section") or it.get("heading") or it.get("title") or "Body")
                if sec not in seen_secs and sec != "Body":
                    seen_secs.add(sec)
                    blocks.append({
                        "paragraph_id": f"{source_id}-h{idx}",
                        "section": sec,
                        "page": it.get("page") if has_pdf else None,
                        "is_heading": True,
                        "heading_level": int(it.get("heading_level", heading_level_of(sec))),
                        "text": sec,
                    })
                if isinstance(it.get("paragraphs"), list):
                    for j, sub in enumerate(it["paragraphs"], start=1):
                        txt = norm_ws(str(sub.get("text", sub) if isinstance(sub, dict) else sub))
                        pid = str(sub.get("paragraph_id") or sub.get("id") or f"{source_id}-s{idx}-p{j}") if isinstance(sub, dict) else f"{source_id}-s{idx}-p{j}"
                        if txt:
                            blocks.append({"paragraph_id": pid, "section": sec, "page": None, "is_heading": False, "heading_level": 0, "text": txt})
                else:
                    txt = norm_ws(str(it.get("text") or it.get("content") or ""))
                    pid = str(it.get("paragraph_id") or it.get("id") or f"{source_id}-p{idx}")
                    if txt:
                        blocks.append({"paragraph_id": pid, "section": sec, "page": it.get("page") if has_pdf else None, "is_heading": False, "heading_level": 0, "text": txt})
    return {
        "source_id": source_id, "title": title,
        "authors": authors if isinstance(authors, list) else [], "doi": doi,
        "has_pdf_pages": has_pdf, "page_count": 0, "encrypted": False,
        "needs_ocr_pages": [], "encoding_issues": [], "blocks": blocks,
    }


def inspect_input_dir(
    input_dir: Path,
    case_json_path: Path | None = None,
    allow_recursive: bool = True,
) -> dict[str, Any]:
    resolved_case = case_json_path or discover_case_json("", input_dir)
    case_data = json.loads(resolved_case.read_text(encoding="utf-8")) if (resolved_case and resolved_case.exists()) else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    docs: list[dict[str, Any]] = []
    walker = input_dir.rglob("*") if allow_recursive else input_dir.iterdir()
    for fpath in sorted(walker):
        if not fpath.is_file() or any(sd in fpath.parts for sd in SKIP_DIRS):
            continue
        if fpath.name in ("case.json", "task.md") or fpath.name.startswith("."):
            continue
        suf = fpath.suffix.lower()
        sid = fpath.stem
        if suf == ".pdf":
            docs.append(parse_pdf(fpath, sid))
        elif suf == ".docx":
            docs.append(parse_docx(fpath, sid))
        elif suf in (".md", ".txt"):
            docs.append(parse_markdown_or_text(fpath, sid))
        elif suf in (".json", ".xml"):
            docs.append(parse_json_or_xml(fpath, sid))

    if not docs and isinstance(case_data.get("paper_text"), str) and case_data["paper_text"].strip():
        docs.append(parse_markdown_text(case_data["paper_text"], "case_paper", str(case_data.get("title") or "Paper")))

    headings: list[dict[str, Any]] = []
    fig_table_refs: list[dict[str, Any]] = []
    terminology_candidates: list[dict[str, Any]] = []
    seen_abbr: set[tuple[str, str]] = set()

    for doc in docs:
        sid = doc["source_id"]
        if not doc.get("title") and case_data.get("title"):
            doc["title"] = case_data["title"]
        if not doc.get("doi") and case_data.get("doi"):
            doc["doi"] = case_data["doi"]
        if not doc.get("authors") and isinstance(case_data.get("authors"), list):
            doc["authors"] = case_data["authors"]

        for b in doc.get("blocks", []):
            if b.get("is_heading"):
                headings.append({
                    "section_id": f"SEC-{len(headings) + 1}",
                    "source_id": sid,
                    "heading": b["text"],
                    "heading_level": b.get("heading_level", 1),
                    "paragraph_id": b["paragraph_id"],
                    "page": b.get("page"),
                })
            for ref in FIG_TAB_RE.findall(b["text"]):
                fig_table_refs.append({"source_id": sid, "ref": ref, "paragraph_id": b["paragraph_id"], "page": b.get("page")})
            for full_t, abbr in ABBR_EN_RE.findall(b["text"]):
                pair = (norm_ws(full_t), abbr)
                if pair not in seen_abbr:
                    seen_abbr.add(pair)
                    terminology_candidates.append({
                        "canonical_term": norm_ws(full_t),
                        "aliases": [abbr],
                        "bilingual_pair": "",
                        "definition": f"{norm_ws(full_t)} ({abbr})",
                        "source_id": sid,
                        "paragraph_id": b["paragraph_id"],
                    })
            for zh_t, en_t in ABBR_ZH_RE.findall(b["text"]):
                pair = (zh_t.strip(), en_t.strip())
                if pair not in seen_abbr:
                    seen_abbr.add(pair)
                    terminology_candidates.append({
                        "canonical_term": zh_t.strip(),
                        "aliases": [en_t.strip()],
                        "bilingual_pair": f"{zh_t.strip()} <-> {en_t.strip()}",
                        "definition": f"{zh_t.strip()} ({en_t.strip()})",
                        "source_id": sid,
                        "paragraph_id": b["paragraph_id"],
                    })

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "input_dir_resolved": str(input_dir),
        "task_excerpt": task_md[:2000],
        "documents": docs,
        "headings": headings,
        "figures_tables_refs": fig_table_refs,
        "terminology_candidates": terminology_candidates,
    }


def render_markdown(parsed: dict[str, Any]) -> str:
    lines = [f"# Parsed Paper Structure (`case_id`: `{parsed.get('case_id', '')}`)", "", "## Heading Skeleton"]
    for h in parsed.get("headings", []):
        indent = "  " * max(0, int(h.get("heading_level", 1)) - 1)
        lines.append(f"{indent}- **{h['heading']}** (`{h['paragraph_id']}`)")
    lines.append("")
    for d in parsed.get("documents", []):
        lines.append(f"## Document `{d['source_id']}`: {d.get('title', '')}")
        if d.get("encrypted"):
            lines.append("- WARNING: Encrypted PDF")
        if d.get("needs_ocr_pages"):
            lines.append(f"- WARNING: Needs OCR on pages {d['needs_ocr_pages']}")
        for b in d.get("blocks", [])[:120]:
            pg = f"p.{b['page']} " if b.get("page") is not None else ""
            lines.append(f"- [{pg}{b['paragraph_id']}] ({b.get('section', '')}): {b['text']}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect paper structure, headings, and bilingual terminology.")
    parser.add_argument("--input-dir", default="", help="Input directory (auto-discovers /input, /app/input, input, .)")
    parser.add_argument("--case-json", default="", help="Optional case.json path")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    in_dir, allow_rec = discover_input_dir(args.input_dir, args.case_json)
    if not in_dir.exists():
        raise SystemExit(f"Input dir not found: {in_dir}")
    case_path = discover_case_json(args.case_json, in_dir)

    parsed = inspect_input_dir(in_dir, case_json_path=case_path, allow_recursive=allow_rec)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(parsed), encoding="utf-8")
    print(json.dumps({"case_id": parsed["case_id"], "headings": len(parsed["headings"]), "docs": len(parsed["documents"]), "terms": len(parsed["terminology_candidates"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
