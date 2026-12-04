#!/usr/bin/env python3
"""
Zero-dependency (Python 3.9+ stdlib) literature translation workorder builder
for product-arena-01-5a9928c1 (Reading 03).
Segments PDF/DOCX/TXT/JSON inputs cleanly in reading order, loads or extracts
domain glossaries, and captures protected numbers, citations, formulas, and negations.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

HEADING_RE = re.compile(
    r"^(?:(?:abstract|introduction|methods?|results?|discussion|conclusions?|references|摘要|引言|方法|结果|讨论|结论|参考文献)\b"
    r"|(?:\d+(?:\.\d+){0,3}|[A-Z]\.\d+|[一二三四五六七八九十]+[、.])\s+\S+)",
    re.IGNORECASE,
)
CAPTION_RE = re.compile(r"^(?:Fig(?:ure)?\.?|Table|Tab\.?|图|表)\s*\d+[A-Za-z]?[:.\s]", re.IGNORECASE)
CITATION_RE = re.compile(r"\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?,\s*\d{4}[a-z]?\)")
FIG_TAB_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Table|Tab\.?|Eq\.?)\s*\(?S?\d+[A-Za-z]?\)?|(?:图|表|式)\s*[（(]?S?\d+[A-Za-z]?[)）]?", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d+(?:\.\d+)?%?")
INLINE_EQ_RE = re.compile(r"\$[^$]+\$|\(\d+(?:\.\d+)?\)\s*$")
EN_NEG_RE = re.compile(
    r"\b(?:not|never|no\s+significant|without|neither|nor|failed\s+to|unable\s+to|non-significant|only\s+if|unless|except\s+when)\b",
    re.IGNORECASE,
)
ZH_NEG_RE = re.compile(r"(?:未见|未出现|没有|并不|并非|不能|未能|不显著|无显著|仅当|除非|除了)")
ACRONYM_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\s/-]{4,45})\s*\(([A-Z][A-Z0-9-]{1,10})\)")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def run_cmd(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


def _decode_pdf_literal(raw_bytes: bytes) -> str:
    out = bytearray()
    i = 0
    n = len(raw_bytes)
    while i < n:
        ch = raw_bytes[i]
        if ch == 0x5C and i + 1 < n:
            nxt = raw_bytes[i + 1]
            mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def extract_pdf_pages_ordered(pdf_path: Path) -> tuple[list[dict[str, Any]], list[int]]:
    """Extract multi-column ordered lines per page via pdftotext -bbox-layout or stdlib fallback."""
    pdftotext_bin = shutil.which("pdftotext")
    pages_lines: list[dict[str, Any]] = []

    if pdftotext_bin:
        rc, xml_out, _ = run_cmd([pdftotext_bin, "-bbox-layout", str(pdf_path), "-"])
        if rc == 0 and "<page" in xml_out:
            root = ET.fromstring(xml_out)
            pnum = 0
            for elem in root.iter():
                if elem.tag.split("}", 1)[-1] != "page":
                    continue
                pnum += 1
                w = float(elem.attrib.get("width", "612") or 612)
                h = float(elem.attrib.get("height", "792") or 792)
                lns: list[dict[str, Any]] = []
                for line_el in elem.iter():
                    if line_el.tag.split("}", 1)[-1] != "line":
                        continue
                    words = [
                        {
                            "xMin": float(we.attrib.get("xMin", "0")),
                            "yMin": float(we.attrib.get("yMin", "0")),
                            "xMax": float(we.attrib.get("xMax", "0")),
                            "yMax": float(we.attrib.get("yMax", "0")),
                            "text": (we.text or "").strip(),
                        }
                        for we in line_el
                        if we.tag.split("}", 1)[-1] == "word" and (we.text or "").strip()
                    ]
                    if not words:
                        continue
                    lns.append(
                        {
                            "xMin": min(wd["xMin"] for wd in words),
                            "yMin": min(wd["yMin"] for wd in words),
                            "xMax": max(wd["xMax"] for wd in words),
                            "yMax": max(wd["yMax"] for wd in words),
                            "text": norm_ws(" ".join(wd["text"] for wd in words)),
                        }
                    )
                pages_lines.append({"page": pnum, "width": w, "height": h, "lines": lns})

    if not pages_lines:
        raw = pdf_path.read_bytes()
        streams: list[bytes] = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
            try:
                streams.append(zlib.decompress(m.group(1)))
            except zlib.error:
                streams.append(m.group(1))
        for idx, st in enumerate(streams, start=1):
            lns = []
            cur_x, cur_y = 50.0, 750.0
            for tok in re.finditer(
                rb"1\s+0\s+0\s+1\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+Tm\b|"
                rb"\(((?:\\.|[^\\)])*)\)\s*(?:Tj|')",
                st,
                re.DOTALL,
            ):
                if tok.group(1) is not None:
                    cur_x, cur_y = float(tok.group(1)), float(tok.group(2))
                elif tok.group(3) is not None:
                    txt = norm_ws(_decode_pdf_literal(tok.group(3)))
                    if txt:
                        lns.append({"xMin": cur_x, "yMin": 800.0 - cur_y, "xMax": cur_x + max(40.0, len(txt) * 5.0), "yMax": 812.0 - cur_y, "text": txt})
            if lns:
                pages_lines.append({"page": idx, "width": 612.0, "height": 792.0, "lines": lns})

    # Strip repeated headers/footers & sort two-column layouts cleanly
    unreadable_pages: list[int] = []
    margin_counts: dict[str, set[int]] = {}
    if len(pages_lines) >= 2:
        for pg in pages_lines:
            ph = pg["height"] or 792.0
            for ln in pg["lines"]:
                if ln["yMin"] < 0.08 * ph or ln["yMax"] > 0.92 * ph:
                    nk = re.sub(r"\d+", "#", ln["text"].lower()).strip()
                    margin_counts.setdefault(nk, set()).add(pg["page"])
    chrome_norm = {k for k, ps in margin_counts.items() if len(ps) >= 2}

    ordered_pages: list[dict[str, Any]] = []
    for pg in pages_lines:
        pw, ph = pg["width"] or 612.0, pg["height"] or 792.0
        body = []
        for ln in pg["lines"]:
            nk = re.sub(r"\d+", "#", ln["text"].lower()).strip()
            if (ln["yMin"] < 0.08 * ph or ln["yMax"] > 0.92 * ph) and (nk in chrome_norm or re.match(r"^\d+$", ln["text"])):
                continue
            body.append(ln)
        non_ws = sum(len(re.sub(r"\s+", "", ln["text"])) for ln in body)
        if non_ws < 25:
            unreadable_pages.append(pg["page"])

        narrow = [ln for ln in body if (ln["xMax"] - ln["xMin"]) <= 0.56 * pw]
        gutter = None
        if len(narrow) >= 6:
            lcnt = sum(1 for ln in narrow if ln["xMax"] <= 0.50 * pw)
            rcnt = sum(1 for ln in narrow if ln["xMin"] >= 0.50 * pw)
            if lcnt >= 3 and rcnt >= 3:
                gutter = 0.50 * pw

        body.sort(key=lambda l: (round(l["yMin"], 1), round(l["xMin"], 1)))
        bands: list[list[dict[str, Any]]] = []
        cur: list[dict[str, Any]] = []
        for ln in body:
            is_span = gutter is None or (ln["xMax"] - ln["xMin"]) > 0.60 * pw or (ln["xMin"] < gutter - 4 and ln["xMax"] > gutter + 4 and (ln["xMax"] - ln["xMin"]) > 0.32 * pw)
            ln["_span"] = is_span
            ln["_col"] = 0 if (is_span or gutter is None or 0.5 * (ln["xMin"] + ln["xMax"]) < gutter) else 1
            if is_span:
                if cur:
                    bands.append(cur)
                    cur = []
                bands.append([ln])
            else:
                cur.append(ln)
        if cur:
            bands.append(cur)

        ordered_lns: list[dict[str, Any]] = []
        for b in bands:
            if not (len(b) == 1 and b[0]["_span"]):
                b.sort(key=lambda l: (l["_col"], round(l["yMin"], 1), round(l["xMin"], 1)))
            ordered_lns.extend(b)

        # Group into paragraphs
        paras: list[str] = []
        grp: list[dict[str, Any]] = []

        def flush() -> None:
            if not grp:
                return
            joined = ""
            for i, g in enumerate(grp):
                t = g["text"]
                if i == 0:
                    joined = t
                elif joined.endswith("-") and len(joined) >= 2 and joined[-2].isalpha() and t and t[0].islower():
                    joined = joined[:-1] + t
                else:
                    joined += " " + t
            joined = norm_ws(joined)
            if joined:
                paras.append(joined)

        for ln in ordered_lns:
            if not grp:
                grp = [ln]
                continue
            prev = grp[-1]
            same_col = prev["_col"] == ln["_col"] and prev["_span"] == ln["_span"]
            gap = ln["yMin"] - prev["yMax"]
            if same_col and -4.0 <= gap <= 11.0 and not HEADING_RE.match(ln["text"]) and not CAPTION_RE.match(ln["text"]) and not (HEADING_RE.match(prev["text"]) and len(prev["text"]) < 120):
                grp.append(ln)
            else:
                flush()
                grp = [ln]
        flush()
        ordered_pages.append({"page": pg["page"], "paragraphs": paras})

    return ordered_pages, sorted(set(unreadable_pages))


def load_glossaries(input_dir: Path, case_data: dict[str, Any]) -> list[dict[str, Any]]:
    glossary: list[dict[str, Any]] = []
    seen_src: set[str] = set()

    def add_entry(src: str, tgt: str, aliases: list[str] | None = None, origin: str = "case_glossary") -> None:
        src_c = norm_ws(src)
        tgt_c = norm_ws(tgt)
        if not src_c or not tgt_c or src_c.lower() in seen_src:
            return
        seen_src.add(src_c.lower())
        glossary.append(
            {
                "term_id": f"TERM-{len(glossary) + 1:03d}",
                "source_term": src_c,
                "target_term": tgt_c,
                "aliases": aliases or [],
                "locked": True,
                "source": origin,
            }
        )

    # Check inline glossary in case.json
    for key in ("terms", "glossary"):
        if isinstance(case_data.get(key), list):
            for item in case_data[key]:
                if isinstance(item, dict):
                    s = item.get("source_term") or item.get("en") or item.get("source") or ""
                    t = item.get("target_term") or item.get("zh") or item.get("target") or ""
                    add_entry(str(s), str(t), item.get("aliases") or [])

    for fname in ("terms.json", "glossary.json"):
        fpath = input_dir / fname
        if fpath.exists():
            data = json.loads(fpath.read_text(encoding="utf-8"))
            items = data.get("terms", data) if isinstance(data, dict) else data
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        s = item.get("source_term") or item.get("en") or item.get("source") or ""
                        t = item.get("target_term") or item.get("zh") or item.get("target") or ""
                        add_entry(str(s), str(t), item.get("aliases") or [])

    for fname in ("terms.csv", "glossary.csv"):
        fpath = input_dir / fname
        if fpath.exists():
            with fpath.open(encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    s = row.get("source_term") or row.get("en") or row.get("source") or ""
                    t = row.get("target_term") or row.get("zh") or row.get("target") or ""
                    add_entry(str(s), str(t))
    return glossary


def extract_segments_from_doc(doc_path: Path) -> tuple[list[dict[str, Any]], list[int]]:
    raw_pages: list[dict[str, Any]] = []
    unreadable_pages: list[int] = []
    sfx = doc_path.suffix.lower()

    if sfx == ".pdf":
        raw_pages, unreadable_pages = extract_pdf_pages_ordered(doc_path)
    elif sfx == ".docx":
        paras: list[str] = []
        with zipfile.ZipFile(doc_path) as zf:
            if "word/document.xml" in zf.namelist():
                root = ET.fromstring(zf.read("word/document.xml"))
                for p in root.iter():
                    if p.tag.endswith("}p"):
                        t = norm_ws("".join(el.text or "" for el in p.iter() if el.tag.endswith("}t")))
                        if t:
                            paras.append(t)
        raw_pages = [{"page": 1, "paragraphs": paras}]
    elif sfx == ".json":
        data = json.loads(doc_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("segments"), list):
            segs = []
            for idx, item in enumerate(data["segments"], start=1):
                txt = norm_ws(str(item.get("source_text") or item.get("text") or ""))
                if txt:
                    segs.append(
                        {
                            "segment_id": str(item.get("segment_id") or f"S{idx:03d}"),
                            "source_document_id": doc_path.name,
                            "page": int(item.get("page", 1)),
                            "section": str(item.get("section", "Body")),
                            "block_type": str(item.get("block_type", "paragraph")),
                            "source_text": txt,
                        }
                    )
            return segs, []
        paras = [norm_ws(str(data))]
        raw_pages = [{"page": 1, "paragraphs": paras}]
    else:
        txt = doc_path.read_text(encoding="utf-8", errors="replace")
        paras = [norm_ws(chunk) for chunk in re.split(r"\n\s*\n", txt) if norm_ws(chunk)]
        raw_pages = [{"page": 1, "paragraphs": paras}]

    segments: list[dict[str, Any]] = []
    cur_section = "Title / Frontmatter"
    seg_idx = 0
    for pg in raw_pages:
        pnum = pg["page"]
        for ptxt in pg["paragraphs"]:
            seg_idx += 1
            btype = "paragraph"
            if seg_idx == 1 and len(ptxt) < 200 and not CAPTION_RE.match(ptxt):
                btype = "title"
                cur_section = "Title"
            elif CAPTION_RE.match(ptxt):
                btype = "caption"
            elif HEADING_RE.match(ptxt) and len(ptxt) < 160:
                btype = "heading"
                cur_section = ptxt
            segments.append(
                {
                    "segment_id": f"S{seg_idx:03d}",
                    "source_document_id": doc_path.name,
                    "page": pnum,
                    "section": cur_section,
                    "block_type": btype,
                    "source_text": ptxt,
                }
            )
    return segments, unreadable_pages


def infer_direction(case_data: dict[str, Any], task_md: str, segments: list[dict[str, Any]]) -> str:
    explicit = str(case_data.get("direction", "")).lower().strip()
    if explicit in ("en->zh", "zh->en"):
        return explicit
    if re.search(r"英译中|翻译成中文|译为中文|translate\s+to\s+chinese|en\s*->\s*zh", task_md, re.I):
        return "en->zh"
    if re.search(r"中译英|翻译成英文|译为英文|translate\s+to\s+english|zh\s*->\s*en", task_md, re.I):
        return "zh->en"
    sample = " ".join(s["source_text"] for s in segments[:10])
    cjk_cnt = len(CJK_RE.findall(sample))
    lat_cnt = len(LATIN_RE.findall(sample))
    return "zh->en" if cjk_cnt > lat_cnt else "en->zh"


def attach_protected_tokens(segments: list[dict[str, Any]]) -> list[str]:
    candidates: list[str] = []
    seen_cand: set[str] = set()
    for seg in segments:
        txt = seg["source_text"]
        citations = CITATION_RE.findall(txt)
        fig_refs = FIG_TAB_RE.findall(txt)
        equations = INLINE_EQ_RE.findall(txt)
        # Strip citations from number scan so [12] isn't miscounted as standalone quantity
        txt_no_cit = CITATION_RE.sub(" ", txt)
        numbers = NUMBER_RE.findall(txt_no_cit)
        neg_en = EN_NEG_RE.findall(txt)
        neg_zh = ZH_NEG_RE.findall(txt)
        seg["protected_tokens"] = {
            "numbers": numbers,
            "citations": citations,
            "figure_table_refs": fig_refs,
            "equations": equations,
            "negation_cues": neg_en + neg_zh,
        }
        for full, acro in ACRONYM_RE.findall(txt):
            key = f"{norm_ws(full)} ({acro})"
            if key.lower() not in seen_cand:
                seen_cand.add(key.lower())
                candidates.append(key)
    return candidates


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare Reading 03 translation workorder.")
    parser.add_argument("--input-dir", type=Path, default=Path("/input"))
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/app/work/translation_workorder.json"))
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args()

    input_dir = args.case_json.parent if args.case_json else args.input_dir
    case_path = args.case_json or (input_dir / "case.json")
    case_data: dict[str, Any] = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    glossary = load_glossaries(input_dir, case_data)
    skip_files = {"case.json", "task.md", "terms.json", "glossary.json", "terms.csv", "glossary.csv"}
    docs = sorted(
        p for p in input_dir.rglob("*")
        if p.is_file() and p.name not in skip_files and p.suffix.lower() in {".pdf", ".docx", ".txt", ".md", ".json"}
    )

    all_segments: list[dict[str, Any]] = []
    unreadable_pages: list[dict[str, Any]] = []
    for d in docs:
        segs, bad_pgs = extract_segments_from_doc(d)
        all_segments.extend(segs)
        for pg in bad_pgs:
            unreadable_pages.append({"source_document_id": d.name, "page": pg})

    # Re-index segment_id globally if multiple docs exist
    for idx, seg in enumerate(all_segments, start=1):
        if len(docs) > 1:
            seg["segment_id"] = f"S{idx:03d}"

    direction = infer_direction(case_data, task_md, all_segments)
    candidate_terms = attach_protected_tokens(all_segments)

    workorder = {
        "case_id": case_data.get("case_id", "UNKNOWN_CASE"),
        "direction": direction,
        "output_contract": case_data.get("output_contract", {}),
        "source_documents": [d.name for d in docs],
        "glossary": glossary,
        "candidate_acronyms": candidate_terms,
        "segments": all_segments,
        "unreadable_pages": unreadable_pages,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(workorder, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.md_out:
        md = [
            f"# Translation Workorder `{workorder['case_id']}` ({direction})",
            f"- Source documents: {workorder['source_documents']}",
            f"- Locked glossary terms: {len(glossary)} | Segments: {len(all_segments)}",
            "",
            "## Locked Glossary",
        ]
        for g in glossary:
            md.append(f"- `{g['term_id']}`: **{g['source_term']}** -> **{g['target_term']}**")
        md.append("\n## Segments")
        for s in all_segments:
            md.append(f"- **[{s['segment_id']} | p.{s['page']} | {s['section']} | {s['block_type']}]** {s['source_text']}")
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text("\n".join(md) + "\n", encoding="utf-8")

    print(json.dumps({"case_id": workorder["case_id"], "direction": direction, "segments": len(all_segments), "locked_terms": len(glossary)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
