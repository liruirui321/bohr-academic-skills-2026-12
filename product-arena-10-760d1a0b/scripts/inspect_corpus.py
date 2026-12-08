#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) multi-paper corpus & JATS/PDF inspector
for product-arena-10-760d1a0b (Reading 15: Literature Knowledge Graph).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

PDF_TEXT_LITERAL_RE = re.compile(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*T[jJ]")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def read_text_safe(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def extract_xml_text(elem: ET.Element) -> str:
    return norm_ws("".join(t for t in elem.itertext() if t))


def discover_input_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        if not explicit.exists() or not explicit.is_dir():
            raise FileNotFoundError(f"Explicit --input-dir does not exist or is not a directory: {explicit}")
        return explicit
    for c in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if c.exists() and c.is_dir():
            return c
    return Path.cwd()


def parse_jats_xml(xml_path: Path, default_source_id: str) -> dict[str, Any]:
    root = ET.fromstring(read_text_safe(xml_path))
    title = ""
    doi = None
    authors: list[str] = []
    paragraphs: list[dict[str, Any]] = []

    for el in root.iter():
        lt = local_tag(el.tag)
        if lt == "article-title" and not title:
            title = extract_xml_text(el)
        elif lt == "article-id" and el.attrib.get("pub-id-type") == "doi" and not doi:
            doi = extract_xml_text(el)
        elif lt == "contrib" and el.attrib.get("contrib-type", "author") == "author":
            surname = ""
            given = ""
            for sub in el.iter():
                slt = local_tag(sub.tag)
                if slt == "surname":
                    surname = extract_xml_text(sub)
                elif slt == "given-names":
                    given = extract_xml_text(sub)
            full = norm_ws(f"{given} {surname}")
            if full:
                authors.append(full)

    def walk_sec(node: ET.Element, current_sec: str, counter: list[int]) -> None:
        sec_title = current_sec
        for child in node:
            lt = local_tag(child.tag)
            if lt == "title" and local_tag(node.tag) in ("sec", "abstract"):
                t_txt = extract_xml_text(child)
                if t_txt:
                    sec_title = t_txt
            elif lt == "p":
                txt = extract_xml_text(child)
                if txt:
                    counter[0] += 1
                    pid = child.attrib.get("id") or f"{default_source_id}-p{counter[0]}"
                    paragraphs.append({"paragraph_id": pid, "section": sec_title or "body", "page": None, "text": txt})
            elif lt in ("sec", "abstract", "body", "back", "table-wrap", "fig"):
                next_sec = sec_title
                if lt == "abstract":
                    next_sec = "Abstract"
                elif lt == "table-wrap":
                    next_sec = f"Table ({child.attrib.get('id', 'table')})"
                elif lt == "fig":
                    next_sec = f"Figure ({child.attrib.get('id', 'fig')})"
                walk_sec(child, next_sec, counter)

    walk_sec(root, "front", [0])
    if not paragraphs:
        for idx, p in enumerate(root.iter(), start=1):
            if local_tag(p.tag) == "p":
                txt = extract_xml_text(p)
                if txt:
                    pid = p.attrib.get("id") or f"{default_source_id}-p{idx}"
                    paragraphs.append({"paragraph_id": pid, "section": "body", "page": None, "text": txt})

    return {
        "source_id": default_source_id,
        "doi": doi,
        "title": title or xml_path.stem,
        "authors": authors,
        "license": None,
        "has_pdf_pages": False,
        "encrypted": False,
        "needs_ocr_pages": [],
        "source_files": [xml_path.name],
        "paragraphs": paragraphs,
    }


def extract_paragraphs_from_json_doc(data: Any, default_source_id: str, file_name: str) -> dict[str, Any]:
    title = ""
    doi = None
    authors: list[str] = []
    lic = None
    paragraphs: list[dict[str, Any]] = []
    has_pdf_pages = False

    if isinstance(data, dict):
        title = str(data.get("title") or data.get("paper_title") or "")
        doi = data.get("doi")
        lic = data.get("license")
        raw_authors = data.get("authors", [])
        if isinstance(raw_authors, list):
            authors = [str(a.get("name", a) if isinstance(a, dict) else a) for a in raw_authors]
        has_pdf_pages = bool(data.get("has_pdf_pages", False))

        cand_lists = (data.get("paragraphs"), data.get("sections"), data.get("blocks"), data.get("content"))
        for clist in cand_lists:
            if isinstance(clist, list) and clist:
                for idx, item in enumerate(clist, start=1):
                    if isinstance(item, str) and norm_ws(item):
                        paragraphs.append({"paragraph_id": f"{default_source_id}-p{idx}", "section": "body", "page": None, "text": norm_ws(item)})
                    elif isinstance(item, dict):
                        sec = str(item.get("section") or item.get("heading") or item.get("title") or "body")
                        pg = item.get("page") if has_pdf_pages else None
                        if isinstance(item.get("paragraphs"), list):
                            for sub_i, sub_p in enumerate(item["paragraphs"], start=1):
                                if isinstance(sub_p, dict):
                                    txt = norm_ws(str(sub_p.get("text") or sub_p.get("content") or ""))
                                    pid = str(sub_p.get("paragraph_id") or sub_p.get("id") or f"{default_source_id}-s{idx}-p{sub_i}")
                                else:
                                    txt = norm_ws(str(sub_p))
                                    pid = f"{default_source_id}-s{idx}-p{sub_i}"
                                if txt:
                                    paragraphs.append({"paragraph_id": pid, "section": sec, "page": pg, "text": txt})
                        else:
                            txt = norm_ws(str(item.get("text") or item.get("content") or item.get("body") or ""))
                            pid = str(item.get("paragraph_id") or item.get("id") or item.get("block_id") or f"{default_source_id}-p{idx}")
                            if txt:
                                paragraphs.append({"paragraph_id": pid, "section": sec, "page": pg, "text": txt})
                if paragraphs:
                    break
        if not paragraphs and isinstance(data.get("abstract"), str) and norm_ws(data["abstract"]):
            paragraphs.append({"paragraph_id": f"{default_source_id}-abs", "section": "Abstract", "page": None, "text": norm_ws(data["abstract"])})

    return {
        "source_id": str((data.get("source_id") if isinstance(data, dict) else None) or default_source_id),
        "doi": doi,
        "title": title or file_name,
        "authors": authors,
        "license": lic,
        "has_pdf_pages": has_pdf_pages,
        "encrypted": False,
        "needs_ocr_pages": [],
        "source_files": [file_name],
        "paragraphs": paragraphs,
    }


def extract_paragraphs_from_text(text_path: Path, default_source_id: str) -> dict[str, Any]:
    raw = read_text_safe(text_path)
    paragraphs: list[dict[str, Any]] = []
    cur_sec = "body"
    title = text_path.stem
    buf: list[str] = []
    idx = 0

    def flush() -> None:
        nonlocal idx
        joined = norm_ws(" ".join(buf))
        buf.clear()
        if joined:
            idx += 1
            paragraphs.append({"paragraph_id": f"{default_source_id}-p{idx}", "section": cur_sec, "page": None, "text": joined})

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped.startswith("#"):
            flush()
            hd = stripped.lstrip("#").strip()
            if title == text_path.stem and stripped.startswith("# "):
                title = hd
            cur_sec = hd or cur_sec
            continue
        buf.append(stripped)
    flush()

    return {
        "source_id": default_source_id,
        "doi": None,
        "title": title,
        "authors": [],
        "license": None,
        "has_pdf_pages": False,
        "encrypted": False,
        "needs_ocr_pages": [],
        "source_files": [text_path.name],
        "paragraphs": paragraphs,
    }


def _page_needs_ocr(pg_txt: str) -> bool:
    stripped = re.sub(r"\s+", "", pg_txt)
    if not stripped:
        return False
    words = re.findall(r"[A-Za-z0-9\u4e00-\u9fff]{2,}", pg_txt)
    return len(stripped) < 15 and len(words) < 3


def extract_paragraphs_from_pdf(pdf_path: Path, default_source_id: str) -> dict[str, Any]:
    raw_bytes = pdf_path.read_bytes()
    encrypted = b"/Encrypt" in raw_bytes
    pdfinfo_bin = shutil.which("pdfinfo")
    pdftotext_bin = shutil.which("pdftotext")
    paragraphs: list[dict[str, Any]] = []
    needs_ocr_pages: list[int] = []
    notes: list[str] = []

    if pdfinfo_bin and not encrypted:
        pr = subprocess.run([pdfinfo_bin, str(pdf_path)], capture_output=True, text=True, timeout=15, check=False)
        if "encrypted: yes" in pr.stdout.lower() or "password" in (pr.stderr or "").lower():
            encrypted = True

    if encrypted:
        notes.append(f"{pdf_path.name} is encrypted and cannot be extracted without decryption.")
    elif pdftotext_bin:
        proc = subprocess.run([pdftotext_bin, str(pdf_path), "-"], capture_output=True, text=True, timeout=15, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            for p_idx, page_txt in enumerate(proc.stdout.split("\f"), start=1):
                if not page_txt.strip():
                    continue
                if _page_needs_ocr(page_txt):
                    needs_ocr_pages.append(p_idx)
                for b_idx, chunk in enumerate(re.split(r"\n\s*\n", page_txt), start=1):
                    txt = norm_ws(chunk)
                    if txt:
                        paragraphs.append({
                            "paragraph_id": f"{default_source_id}-p{p_idx}-b{b_idx}",
                            "section": f"page_{p_idx}",
                            "page": p_idx,
                            "text": txt,
                        })
        else:
            notes.append(f"pdftotext failed or returned empty output for {pdf_path.name}")
    else:
        notes.append(f"pdftotext not available to parse {pdf_path.name}")

    if not paragraphs and not encrypted:
        chunks = []
        for m in PDF_TEXT_LITERAL_RE.finditer(raw_bytes):
            s = m.group(1).replace(rb"\(", b"(").replace(rb"\)", b")").replace(rb"\\", b"\\")
            txt = norm_ws(s.decode("latin-1", errors="ignore"))
            if txt:
                chunks.append(txt)
        if chunks:
            paragraphs.append({
                "paragraph_id": f"{default_source_id}-p1-b1",
                "section": "page_1",
                "page": 1,
                "text": " ".join(chunks),
            })
        else:
            needs_ocr_pages.append(1)

    return {
        "source_id": default_source_id,
        "doi": None,
        "title": pdf_path.stem,
        "authors": [],
        "license": None,
        "has_pdf_pages": True,
        "encrypted": encrypted,
        "needs_ocr_pages": needs_ocr_pages,
        "source_files": [pdf_path.name],
        "paragraphs": paragraphs,
        "extraction_notes": notes,
    }


def load_json_safe(path: Path) -> Any:
    return json.loads(read_text_safe(path))


def inspect_input_dir(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    case_data = load_json_safe(case_path) if case_path.exists() else {}
    task_md_path = input_dir / "task.md"
    task_md = read_text_safe(task_md_path) if task_md_path.exists() else ""

    manifest_path = input_dir / "corpus-manifest.json"
    manifest = load_json_safe(manifest_path) if manifest_path.exists() else None

    docs_by_id: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []

    def register_doc(doc: dict[str, Any]) -> None:
        sid = doc["source_id"]
        if sid not in docs_by_id:
            docs_by_id[sid] = doc
            return
        existing = docs_by_id[sid]
        for sf in doc.get("source_files", []):
            if sf not in existing["source_files"]:
                existing["source_files"].append(sf)
        if not existing.get("paragraphs") and doc.get("paragraphs"):
            existing["paragraphs"] = doc["paragraphs"]
        if not existing.get("doi") and doc.get("doi"):
            existing["doi"] = doc["doi"]
        if (not existing.get("title") or existing["title"] in existing["source_files"]) and doc.get("title"):
            existing["title"] = doc["title"]
        if not existing.get("authors") and doc.get("authors"):
            existing["authors"] = doc["authors"]
        if doc.get("encrypted"):
            existing["encrypted"] = True
        if doc.get("needs_ocr_pages"):
            existing.setdefault("needs_ocr_pages", []).extend(doc["needs_ocr_pages"])

    manifest_entries: list[dict[str, Any]] = []
    if isinstance(manifest, dict):
        manifest_entries = manifest.get("sources") or manifest.get("documents") or manifest.get("papers") or []
    elif isinstance(manifest, list):
        manifest_entries = manifest

    consumed_files: set[str] = {"case.json", "task.md", "corpus-manifest.json"}
    for idx, entry in enumerate(manifest_entries, start=1):
        if not isinstance(entry, dict):
            continue
        sid = str(entry.get("source_id") or entry.get("id") or f"paper_{idx}")
        rel_files = [str(entry[k]) for k in ("file", "path", "material_file", "xml_file") if entry.get(k)]
        if isinstance(entry.get("files"), list):
            rel_files.extend(str(f) for f in entry["files"])

        doc_obj: dict[str, Any] = {
            "source_id": sid,
            "doi": entry.get("doi"),
            "title": str(entry.get("title") or sid),
            "authors": entry.get("authors") if isinstance(entry.get("authors"), list) else [],
            "license": entry.get("license"),
            "source_hash": entry.get("source_hash") or entry.get("sha256"),
            "has_pdf_pages": bool(entry.get("has_pdf_pages", False)),
            "encrypted": False,
            "needs_ocr_pages": [],
            "source_files": [],
            "paragraphs": [],
        }
        for rf in rel_files:
            p = input_dir / rf
            if not p.exists():
                p = input_dir / Path(rf).name
            if not p.exists():
                warnings.append(f"Manifest file missing on disk: {rf}")
                continue
            consumed_files.add(p.name)
            parsed: dict[str, Any] | None = None
            if p.suffix.lower() == ".xml":
                parsed = parse_jats_xml(p, sid)
            elif p.suffix.lower() == ".json":
                parsed = extract_paragraphs_from_json_doc(load_json_safe(p), sid, p.name)
            elif p.suffix.lower() in (".md", ".txt"):
                parsed = extract_paragraphs_from_text(p, sid)
            elif p.suffix.lower() == ".pdf":
                parsed = extract_paragraphs_from_pdf(p, sid)
            if parsed:
                doc_obj["source_files"].append(p.name)
                if parsed.get("encrypted"):
                    doc_obj["encrypted"] = True
                if parsed.get("needs_ocr_pages"):
                    doc_obj["needs_ocr_pages"].extend(parsed["needs_ocr_pages"])
                if parsed["paragraphs"] and not doc_obj["paragraphs"]:
                    doc_obj["paragraphs"] = parsed["paragraphs"]
                    doc_obj["has_pdf_pages"] = parsed["has_pdf_pages"]
        register_doc(doc_obj)

    for fname, default_sid in (("primary-material.json", "paper_1"), ("secondary-material.json", "paper_2"), ("secondary-publisher.xml", "paper_2")):
        fpath = input_dir / fname
        if not fpath.exists() or fname in consumed_files:
            continue
        consumed_files.add(fname)
        parsed = parse_jats_xml(fpath, default_sid) if fpath.suffix.lower() == ".xml" else extract_paragraphs_from_json_doc(load_json_safe(fpath), default_sid, fname)
        register_doc(parsed)

    mat_path = input_dir / "material.json"
    if mat_path.exists() and "material.json" not in consumed_files:
        consumed_files.add("material.json")
        mat_data = load_json_safe(mat_path)
        if isinstance(mat_data, dict) and isinstance(mat_data.get("paragraphs"), list):
            grouped: dict[str, list[dict[str, Any]]] = {}
            for idx, item in enumerate(mat_data["paragraphs"], start=1):
                if not isinstance(item, dict):
                    continue
                sid = str(item.get("source_id") or item.get("doc_id") or "paper_1")
                txt = norm_ws(str(item.get("text") or item.get("content") or ""))
                if not txt:
                    continue
                grouped.setdefault(sid, []).append({
                    "paragraph_id": str(item.get("paragraph_id") or item.get("id") or f"{sid}-p{idx}"),
                    "section": str(item.get("section") or "body"),
                    "page": None,
                    "text": txt,
                })
            for sid, plist in grouped.items():
                register_doc({
                    "source_id": sid,
                    "doi": case_data.get("doi") if sid in ("paper_1", "primary") else None,
                    "title": case_data.get("title", sid) if sid in ("paper_1", "primary") else sid,
                    "authors": case_data.get("authors", []) if sid in ("paper_1", "primary") else [],
                    "license": None,
                    "has_pdf_pages": False,
                    "encrypted": False,
                    "needs_ocr_pages": [],
                    "source_files": ["material.json"],
                    "paragraphs": plist,
                })

    for fpath in sorted(input_dir.iterdir()):
        if not fpath.is_file() or fpath.name in consumed_files or fpath.name.startswith("."):
            continue
        sid = fpath.stem
        suf = fpath.suffix.lower()
        if suf == ".xml":
            register_doc(parse_jats_xml(fpath, sid))
        elif suf == ".json":
            register_doc(extract_paragraphs_from_json_doc(load_json_safe(fpath), sid, fpath.name))
        elif suf in (".md", ".txt"):
            register_doc(extract_paragraphs_from_text(fpath, sid))
        elif suf == ".pdf":
            register_doc(extract_paragraphs_from_pdf(fpath, sid))

    docs_list = list(docs_by_id.values())
    if docs_list:
        first = docs_list[0]
        if not first.get("doi") and case_data.get("doi"):
            first["doi"] = case_data["doi"]
        if (not first.get("title") or first["title"] in first.get("source_files", [])) and case_data.get("title"):
            first["title"] = case_data["title"]
        if not first.get("authors") and isinstance(case_data.get("authors"), list):
            first["authors"] = case_data["authors"]

    for d in docs_list:
        d["paragraph_count"] = len(d.get("paragraphs", []))
        if d.get("encrypted"):
            warnings.append(f"Document {d['source_id']} is encrypted and unreadable")
        elif d.get("needs_ocr_pages"):
            warnings.append(f"Document {d['source_id']} has OCR-required pages: {d['needs_ocr_pages']}")
        elif d["paragraph_count"] == 0:
            warnings.append(f"Document {d['source_id']} yielded 0 parsed paragraphs")

    return {
        "case_id": case_data.get("case_id", ""),
        "output_contract": case_data.get("output_contract", {}),
        "task_excerpt": task_md[:2000],
        "document_count": len(docs_list),
        "documents": docs_list,
        "warnings": warnings,
    }


def render_markdown(index: dict[str, Any]) -> str:
    lines = [
        f"# Corpus Index (`case_id`: `{index.get('case_id', '')}`)",
        "",
        f"- Independent documents detected: {index.get('document_count', 0)}",
        "",
    ]
    for doc in index.get("documents", []):
        lines.append(f"## `{doc['source_id']}` — {doc.get('title', '')}")
        lines.append(f"- DOI: `{doc.get('doi')}` | Authors: {', '.join(doc.get('authors', [])) or 'unreported'}")
        lines.append(f"- `has_pdf_pages`: `{doc.get('has_pdf_pages')}` | `encrypted`: `{doc.get('encrypted', False)}` | Paragraphs: {doc.get('paragraph_count', 0)}")
        lines.append("")
        for p in doc.get("paragraphs", [])[:80]:
            pg_tag = f" | page={p['page']}" if p.get("page") is not None else ""
            lines.append(f"- **[{p['paragraph_id']}]** ({p.get('section', 'body')}{pg_tag}): {p['text']}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect multi-paper corpus and build provenance index.")
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    try:
        in_dir = discover_input_dir(args.input_dir)
    except FileNotFoundError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    idx = inspect_input_dir(in_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(idx), encoding="utf-8")
    print(json.dumps({"case_id": idx["case_id"], "document_count": idx["document_count"], "warnings": idx["warnings"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
