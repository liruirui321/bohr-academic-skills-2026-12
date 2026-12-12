#!/usr/bin/env python3
"""
Zero-dependency OpenXML (.docx) target & fact-anchor extractor for ai-e194e609 (v2.0.0).

Auto-discovers inputs across [explicit, case_json.parent, /input, /app/input, ./input,
./materials, .] skipping empty or hidden-only dirs (e.g. .DS_Store). Extracts E01-E09
targets, highlights, native comments, locked spans, global_boundary_anchors, and fact_anchors.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

EXTRACTOR_VERSION = "2.0.0"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_TAG = f"{{{W_NS}}}"

TARGET_ID_RE = re.compile(r"(?<![A-Za-z0-9])(E\d{2})(?![A-Za-z0-9])")
HEADING_TEXT_RE = re.compile(
    r"^(第[一二三四五六七八九十百]+[章节部分]|[一二三四五六七八九十]+[、.．]|"
    r"\d+(?:\.\d+){0,3}\s+\S+|(?:Abstract|Introduction|Methods?|Results?|Discussion|Limitations?|Ethics?|References)\b)"
)
SCOPE_KEYWORDS = ("编辑范围", "编辑要求", "锁定", "只读", "不可修改", "未编号段落", "作者要求", "保真", "Author", "Scope", "Locked")
IGNORED_SHADING = {"", "auto", "none", "ffffff", "000000"}
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", "output", "work"}
NON_BREAKING_XML_TAGS = {f"{W_TAG}bookmarkStart", f"{W_TAG}bookmarkEnd", f"{W_TAG}proofErr", f"{W_TAG}permStart", f"{W_TAG}permEnd"}

BOUNDARY_BUCKETS: dict[str, tuple[str, ...]] = {
    "research_design_and_methods": (
        "概念方案", "拟验证", "待冻结", "未开展", "观察性", "零模型", "随机对照", "样本",
        "proposed", "planned", "self-reported", "interactional", "constructed example",
    ),
    "applicability_and_exclusions": (
        "仅适用", "限于", "外推", "例外", "排除", "不适用", "适用范围", "limited to", "cannot be generalized", "exception",
    ),
    "limitations_and_caveats": ("局限", "尚不足", "未证实", "有待", "初步", "limitation", "preliminary", "exploratory"),
    "ethics_and_locks": ("只读", "锁定", "不可修改", "未编号段落", "验收条件", "伦理", "[LOCKED]", "【锁定】"),
    "definitions_and_constructs": ("定义为", "界定", "机制解释", "code-switching", "operationalized"),
}

NUMBER_UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?(?:\s*(?:%|‰|m/s|mm/s|mL/min/1\.73m²|mmHg|MPa|kW|MW|Hz|kHz|MHz|dB|mm|cm|km|m²|m|kg|g|mg|°C|°|周|天|年|月|次|例|份|项|个|种|阶段))?"
)
CITATION_RE = re.compile(
    r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|"
    r"\([A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?(?:;\s*[A-Z][A-Za-z\-]+[^)]*\d{4}[a-z]?)*\))"
)
LOCKED_SPAN_RE = re.compile(r"(?:\[LOCKED\]\s*(.*?)\s*\[/LOCKED\]|【锁定】\s*(.*?)\s*【/锁定】)", re.DOTALL)
EPISTEMIC_MARKERS = (
    "概念方案", "拟验证", "拟开展", "拟于", "拟在", "拟设", "待冻结", "待验证", "尚待", "暂定",
    "未开展", "尚未开展", "计划", "构造示例", "仅作示例", "自述", "自我报告", "初步",
    "proposed", "planned", "to be verified", "to be tested", "pending", "not yet implemented",
    "constructed example", "illustrative example", "hypothetical", "self-reported", "perceived",
)
COMPARISON_NEGATION_MARKERS = (
    "上升", "下降", "增加", "减少", "高于", "低于", "显著", "例外", "唯独", "仅", "并非", "不足", "未", "不",
    "increase", "decrease", "higher", "lower", "except", "only", "not", "cannot", "rather than", "limited to",
)


def w_attr(elem: ET.Element, name: str) -> str:
    return elem.attrib.get(f"{W_TAG}{name}", elem.attrib.get(name, ""))


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _has_visible_files(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit is not None and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit).resolve()
    if case_json is not None and str(case_json).strip():
        cp = Path(case_json)
        if cp.exists() and cp.parent.is_dir():
            return cp.parent.resolve()
    for cand in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")):
        if _has_visible_files(cand):
            return cand.resolve()
    return Path(".").resolve()


def discover_case_json(explicit: Path | str | None = None, input_dir: Path | str | None = None) -> Path | None:
    """Locate case.json or input.json across standard Harbor and fallback locations."""
    if explicit is not None and str(explicit).strip() and Path(explicit).is_file():
        return Path(explicit).resolve()
    cands = [Path(input_dir)] if (input_dir is not None and str(input_dir).strip() and _has_visible_files(Path(input_dir))) else []
    cands.extend(d for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(d))
    for d in cands:
        for name in ("case.json", "input.json"):
            if (p := d / name).is_file():
                return p.resolve()
    return None


def resolve_docx_path(
    explicit_docx: str | None, input_data: dict[str, Any], input_json_path: Path | None, input_dir: Path | None = None,
) -> Path | None:
    if explicit_docx:
        return Path(explicit_docx)
    material = input_data.get("material") or {}
    rel_path = material.get("path") or material.get("filename")
    roots: list[Path] = [r for r in (input_json_path.parent if input_json_path else None, input_dir) if r is not None]
    seen = {r.resolve() for r in roots if r.exists()}
    for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path("/app/work"), Path(".")):
        if _has_visible_files(d) and d.resolve() not in seen:
            roots.append(d)
            seen.add(d.resolve())
    if rel_path:
        for root in roots:
            if (cand := (root / rel_path).resolve()).is_file():
                return cand
        fname = Path(rel_path).name
        for root in roots:
            for sub in (root, root / "materials"):
                if (cand := (sub / fname).resolve()).is_file():
                    return cand
        return (input_json_path.parent / rel_path) if input_json_path else Path(rel_path)
    for root in roots:
        if root.is_dir():
            found = sorted(
                p for p in root.rglob("*.docx")
                if p.is_file() and not p.name.startswith(".") and not (set(p.relative_to(root).parts) & IGNORED_DIRS)
            )
            if found:
                return found[0]
    return None


def parse_comments(zf: zipfile.ZipFile) -> dict[str, dict[str, str]]:
    if "word/comments.xml" not in zf.namelist():
        return {}
    comments: dict[str, dict[str, str]] = {}
    root = ET.fromstring(zf.read("word/comments.xml"))
    for c_elem in root.findall(f".//{W_TAG}comment"):
        cid = w_attr(c_elem, "id")
        parts = [t.text for t in c_elem.findall(f".//{W_TAG}t") if t.text]
        comments[cid] = {"id": cid, "author": w_attr(c_elem, "author"), "date": w_attr(c_elem, "date"), "text": "".join(parts).strip()}
    return comments


def detect_run_highlight(r_elem: ET.Element) -> tuple[bool, str]:
    if (rpr := r_elem.find(f"{W_TAG}rPr")) is None:
        return False, ""
    if (hl := rpr.find(f"{W_TAG}highlight")) is not None:
        if (val := w_attr(hl, "val").strip().lower()) and val != "none":
            return True, f"highlight:{val}"
    if (shd := rpr.find(f"{W_TAG}shd")) is not None:
        if (fill := w_attr(shd, "fill").strip().lower()) not in IGNORED_SHADING:
            return True, f"shading:#{fill}"
    return False, ""


def extract_run_text(r_elem: ET.Element) -> str:
    chunks: list[str] = []
    for child in r_elem:
        if child.tag in (f"{W_TAG}t", f"{W_TAG}delText") and child.text:
            chunks.append(child.text)
        elif child.tag == f"{W_TAG}tab":
            chunks.append("\t")
        elif child.tag in (f"{W_TAG}br", f"{W_TAG}cr"):
            chunks.append("\n")
    return "".join(chunks)


def parse_paragraph(
    p_elem: ET.Element, comments_map: dict[str, dict[str, str]], location: str, block_index: int, active_comments: set[str],
) -> dict[str, Any]:
    p_style = ""
    if (ppr := p_elem.find(f"{W_TAG}pPr")) is not None and (ps := ppr.find(f"{W_TAG}pStyle")) is not None:
        p_style = w_attr(ps, "val")
    full_parts: list[str] = []
    hl_segments: list[dict[str, Any]] = []
    para_comment_ids: set[str] = set(active_comments)
    cur_hl: dict[str, Any] | None = None

    def flush_hl() -> None:
        nonlocal cur_hl
        if cur_hl is not None and cur_hl["text"].strip():
            hl_segments.append(cur_hl)
        cur_hl = None

    def process_run(r_elem: ET.Element) -> None:
        nonlocal cur_hl
        for cref in r_elem.findall(f".//{W_TAG}commentReference"):
            if cid := w_attr(cref, "id"):
                para_comment_ids.add(cid)
        if not (r_text := extract_run_text(r_elem)):
            return
        start_offset = sum(len(x) for x in full_parts)
        full_parts.append(r_text)
        is_hl, hl_kind = detect_run_highlight(r_elem)
        if is_hl:
            if cur_hl is None:
                cur_hl = {"text": r_text, "start": start_offset, "end": start_offset + len(r_text), "kinds": [hl_kind], "comment_ids": sorted(active_comments)}
            else:
                cur_hl["text"] += r_text
                cur_hl["end"] = start_offset + len(r_text)
                if hl_kind not in cur_hl["kinds"]:
                    cur_hl["kinds"].append(hl_kind)
                for cid in active_comments:
                    if cid not in cur_hl["comment_ids"]:
                        cur_hl["comment_ids"].append(cid)
        else:
            flush_hl()

    for child in p_elem:
        tag = child.tag
        if tag == f"{W_TAG}commentRangeStart":
            if cid := w_attr(child, "id"):
                active_comments.add(cid)
                para_comment_ids.add(cid)
        elif tag == f"{W_TAG}commentRangeEnd":
            active_comments.discard(w_attr(child, "id"))
        elif tag in NON_BREAKING_XML_TAGS or tag == f"{W_TAG}pPr":
            continue
        elif tag == f"{W_TAG}r":
            process_run(child)
        elif sub_runs := child.findall(f".//{W_TAG}r"):
            for sub_r in sub_runs:
                process_run(sub_r)
        else:
            flush_hl()
    flush_hl()

    full_text = "".join(full_parts).strip()
    is_heading = bool(p_style.lower().startswith("heading") or "标题" in p_style or (len(full_text) <= 80 and HEADING_TEXT_RE.match(full_text)))
    attached = [comments_map[cid] for cid in sorted(para_comment_ids, key=lambda x: (len(x), x)) if cid in comments_map]
    return {
        "block_index": block_index, "location": location, "kind": "paragraph",
        "style": p_style, "is_heading": is_heading, "text": full_text, "highlights": hl_segments, "comments": attached,
    }


def walk_document_blocks(doc_root: ET.Element, comments_map: dict[str, dict[str, str]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    body = doc_root.find(f"{W_TAG}body")
    if body is None:
        return [], []
    blocks: list[dict[str, Any]] = []
    tables_summary: list[dict[str, Any]] = []
    active_comments: set[str] = set()
    p_counter = t_counter = 0

    for child in body:
        if child.tag == f"{W_TAG}p":
            p_counter += 1
            blocks.append(parse_paragraph(child, comments_map, f"P{p_counter}", len(blocks), active_comments))
        elif child.tag == f"{W_TAG}tbl":
            t_counter += 1
            rows_text: list[list[str]] = []
            for r_idx, tr in enumerate(child.findall(f"{W_TAG}tr"), start=1):
                row_cells: list[str] = []
                for c_idx, tc in enumerate(tr.findall(f"{W_TAG}tc"), start=1):
                    cell_texts: list[str] = []
                    for p_idx, p_elem in enumerate(tc.findall(f"{W_TAG}p"), start=1):
                        blk = parse_paragraph(p_elem, comments_map, f"T{t_counter}-R{r_idx}-C{c_idx}-P{p_idx}", len(blocks), active_comments)
                        blk["kind"] = "table_cell_paragraph"
                        blk["table_id"] = f"T{t_counter}"
                        blocks.append(blk)
                        if blk["text"]:
                            cell_texts.append(blk["text"])
                    row_cells.append("\n".join(cell_texts))
                rows_text.append(row_cells)
            tables_summary.append({"table_id": f"T{t_counter}", "rows": rows_text})
    return blocks, tables_summary


def extract_table_target_map(tables_summary: list[dict[str, Any]], blocks: list[dict[str, Any]]) -> tuple[list[dict[str, str]], set[str]]:
    mappings: list[dict[str, str]] = []
    registry_table_ids: set[str] = set()
    highlighted_table_ids = {b.get("table_id") for b in blocks if b.get("table_id") and b.get("highlights")}
    for tbl in tables_summary:
        tid = tbl["table_id"]
        if tid in highlighted_table_ids:
            continue
        row_matches: list[dict[str, str]] = []
        for row in tbl.get("rows", []):
            if len(row) >= 2 and (m := re.match(r"^(E\d{2})$", row[0].strip())):
                snippets = [c.strip() for c in row[1:] if len(c.strip()) >= 4]
                row_matches.append({
                    "target_id": m.group(1), "table_id": tid,
                    "row_text": " | ".join(c.strip() for c in row if c.strip()),
                    "anchor_snippet": max(snippets, key=len) if snippets else "",
                })
        if len(row_matches) >= 2:
            registry_table_ids.add(tid)
            mappings.extend(row_matches)
    return mappings, registry_table_ids


def build_outline_scope_and_anchors(
    blocks: list[dict[str, Any]], tables_summary: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, str], dict[str, list[dict[str, str]]]]:
    outline, scope_notes, block_section_map = [], [], {}
    anchors: dict[str, list[dict[str, str]]] = {k: [] for k in BOUNDARY_BUCKETS}
    seen_keys: set[tuple[str, str]] = set()
    current_section = "(文档开头)"

    for blk in blocks:
        text = blk["text"]
        if not text:
            block_section_map[blk["block_index"]] = current_section
            continue
        if blk["is_heading"] and blk["kind"] == "paragraph":
            current_section = text
            outline.append({"location": blk["location"], "heading": text})
        block_section_map[blk["block_index"]] = current_section
        if any(kw in text for kw in SCOPE_KEYWORDS) and not blk["highlights"]:
            scope_notes.append({"location": blk["location"], "text": text})
        low = text.lower()
        for bucket, kws in BOUNDARY_BUCKETS.items():
            if any(kw.lower() in low for kw in kws) and (bucket, blk["location"]) not in seen_keys:
                seen_keys.add((bucket, blk["location"]))
                anchors[bucket].append({"location": blk["location"], "section": current_section, "text": text})
    for tbl in tables_summary:
        if any(kw in " ".join(" ".join(r) for r in tbl["rows"]) for kw in SCOPE_KEYWORDS):
            scope_notes.append({"location": tbl["table_id"], "table_rows": tbl["rows"]})
    return outline, scope_notes, block_section_map, anchors


def detect_language(text: str) -> str:
    cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", text))
    ascii_alpha = len(re.findall(r"[A-Za-z]", text))
    return "en" if (ascii_alpha > cjk_cnt * 2 and cjk_cnt <= 3) else "zh"


def compute_fact_anchors(text: str, target_id: str) -> dict[str, Any]:
    cleaned = re.sub(rf"^[\[\(【]?\s*{re.escape(target_id)}\s*[\]\)】]?[:：｜\s-]*", "", text.strip())
    cleaned = TARGET_ID_RE.sub("", cleaned)
    citations = CITATION_RE.findall(text)
    cleaned_no_cites = CITATION_RE.sub(" ", cleaned)
    numbers = list(dict.fromkeys(m.group(0).strip() for m in NUMBER_UNIT_RE.finditer(cleaned_no_cites) if m.group(0).strip()))
    locked = [g1 or g2 for g1, g2 in LOCKED_SPAN_RE.findall(text) if (g1 or g2).strip()]
    low = text.lower()
    return {
        "detected_language": detect_language(text),
        "numbers_and_units": numbers,
        "citations": list(dict.fromkeys(citations)),
        "locked_spans": locked,
        "epistemic_status_markers": [m for m in EPISTEMIC_MARKERS if m.lower() in low],
        "comparison_negation_markers": [m for m in COMPARISON_NEGATION_MARKERS if m.lower() in low],
    }


def match_target_id(
    text: str, full_para_text: str, comments: list[dict[str, str]], table_map: list[dict[str, str]], claimed_ids: set[str],
) -> tuple[str | None, str]:
    for c in comments:
        if (m := TARGET_ID_RE.search(c["text"])) and m.group(1) not in claimed_ids:
            return m.group(1), "comment"
    for src_text, src_name in ((full_para_text, "paragraph_tag"), (text, "highlight_text")):
        if (m := TARGET_ID_RE.search(src_text)) and m.group(1) not in claimed_ids:
            return m.group(1), src_name
    hl_norm, para_norm = normalize_ws(text), normalize_ws(full_para_text)
    for row in table_map:
        eid = row["target_id"]
        if eid not in claimed_ids and (snip_norm := normalize_ws(row.get("anchor_snippet", ""))):
            if snip_norm in hl_norm or hl_norm in snip_norm or snip_norm in para_norm:
                return eid, "target_table"
    return None, "inferred_sequential"


def collect_context(blocks: list[dict[str, Any]], center_idx: int, window: int) -> dict[str, list[dict[str, str]]]:
    non_empty = [b for b in blocks if b["text"]]
    pos = next((i for i, b in enumerate(non_empty) if b["block_index"] == center_idx), None)
    if pos is None:
        return {"before": [], "after": []}
    return {
        "before": [{"location": b["location"], "text": b["text"]} for b in non_empty[max(0, pos - window) : pos]],
        "after": [{"location": b["location"], "text": b["text"]} for b in non_empty[pos + 1 : pos + 1 + window]],
    }


def build_targets(
    blocks: list[dict[str, Any]], comments_map: dict[str, dict[str, str]], tables_summary: list[dict[str, Any]], context_window: int,
) -> list[dict[str, Any]]:
    _, _, block_section_map, _ = build_outline_scope_and_anchors(blocks, tables_summary)
    table_map, table_ids = extract_table_target_map(tables_summary, blocks)
    raw_items: list[dict[str, Any]] = []
    claimed_ids: set[str] = set()

    for blk in blocks:
        if blk.get("table_id") in table_ids:
            continue
        bidx, sec = blk["block_index"], block_section_map.get(blk["block_index"], "")
        if blk["highlights"]:
            hl_texts = [hl["text"].strip() for hl in blk["highlights"] if hl["text"].strip()]
            hl_kinds = sorted({k for hl in blk["highlights"] for k in hl["kinds"]})
            hl_cids = sorted({cid for hl in blk["highlights"] for cid in hl.get("comment_ids", [])})
            attached = [comments_map[cid] for cid in hl_cids if cid in comments_map] or blk["comments"]
            tid, tid_src = match_target_id(" ".join(hl_texts), blk["text"], attached, table_map, claimed_ids)
            if tid:
                claimed_ids.add(tid)
            raw_items.append({
                "target_id": tid, "id_source": tid_src, "location": blk["location"], "section": sec,
                "original_paragraph": blk["text"], "highlighted_spans": hl_texts, "highlight_kinds": hl_kinds,
                "comments": attached, "context": collect_context(blocks, bidx, context_window),
            })
        elif blk["comments"] and blk["text"]:
            tid, tid_src = match_target_id(blk["text"], blk["text"], blk["comments"], table_map, claimed_ids)
            if tid:
                claimed_ids.add(tid)
            raw_items.append({
                "target_id": tid, "id_source": tid_src, "location": blk["location"], "section": sec,
                "original_paragraph": blk["text"], "highlighted_spans": [blk["text"]], "highlight_kinds": ["comment_only"],
                "comments": blk["comments"], "context": collect_context(blocks, bidx, context_window),
            })

    seq = 1
    for item in raw_items:
        if not item["target_id"]:
            while f"E{seq:02d}" in claimed_ids:
                seq += 1
            item["target_id"] = f"E{seq:02d}"
            claimed_ids.add(item["target_id"])
            seq += 1
        item["fact_anchors"] = compute_fact_anchors(item["original_paragraph"], item["target_id"])
    raw_items.sort(key=lambda x: x["target_id"])
    return raw_items


def extract(
    input_json_path: Path | None, explicit_docx: str | None = None, context_window: int = 2, input_dir: Path | None = None,
) -> dict[str, Any]:
    input_data: dict[str, Any] = json.loads(input_json_path.read_text(encoding="utf-8-sig")) if (input_json_path and input_json_path.is_file()) else {}
    case_id = str(input_data.get("case_id") or (input_dir.name if input_dir else "UNKNOWN"))
    docx_path = resolve_docx_path(explicit_docx, input_data, input_json_path, input_dir)
    expected_sha = (input_data.get("material") or {}).get("sha256")

    if docx_path is None or not docx_path.is_file():
        return {
            "extractor_version": EXTRACTOR_VERSION, "case_id": case_id,
            "status": "failed", "status_reason": f"Target .docx not found: {docx_path or '(unresolved)'}",
            "source_file": str(docx_path or ""), "source_sha256": None, "expected_sha256": expected_sha,
            "sha256_matched": None, "targets": [], "uncertainties": [f"Target .docx file missing: {docx_path or '(unresolved)'}"],
        }

    actual_sha = compute_sha256(docx_path)
    sha_matched = (actual_sha == expected_sha) if expected_sha else None
    uncertainties = [f"SHA-256 mismatch: expected={expected_sha}, actual={actual_sha}"] if sha_matched is False else []

    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError("Missing word/document.xml")
            comments_map = parse_comments(zf)
            doc_root = ET.fromstring(zf.read("word/document.xml"))
    except (zipfile.BadZipFile, ET.ParseError, ValueError) as exc:
        return {
            "extractor_version": EXTRACTOR_VERSION, "case_id": case_id,
            "status": "failed", "status_reason": f"Corrupt or invalid .docx OpenXML: {exc}",
            "source_file": str(docx_path), "source_sha256": actual_sha, "expected_sha256": expected_sha,
            "sha256_matched": sha_matched, "targets": [], "uncertainties": uncertainties + [f"Failed to parse .docx OpenXML: {exc}"],
        }

    blocks, tables_summary = walk_document_blocks(doc_root, comments_map)
    outline, scope_notes, _, global_anchors = build_outline_scope_and_anchors(blocks, tables_summary)
    targets = build_targets(blocks, comments_map, tables_summary, context_window)

    exp_cnt = int(input_data.get("expected_target_count") or 0)
    if not targets:
        status, status_reason = "cannot_determine", "No E01-E09 highlighted or comment-anchored targets found."
        uncertainties.append(status_reason)
    elif exp_cnt and len(targets) < exp_cnt:
        status, status_reason = "partial", f"Extracted {len(targets)}/{exp_cnt} expected targets."
        uncertainties.append(status_reason)
    else:
        status, status_reason = "success", f"Extracted {len(targets)} numbered targets and fact anchors cleanly."

    full_text_blocks = [{"location": b["location"], "text": b["text"]} for b in blocks if b["text"]]
    return {
        "extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": status, "status_reason": status_reason,
        "source_file": str(docx_path), "source_sha256": actual_sha, "expected_sha256": expected_sha, "sha256_matched": sha_matched,
        "case_specific_instruction": input_data.get("case_specific_instruction", ""),
        "output_contract": input_data.get("output_contract"), "instruction": input_data.get("instruction", ""),
        "stats": {
            "total_blocks": len(blocks), "non_empty_blocks": len(full_text_blocks),
            "tables_count": len(tables_summary), "comments_count": len(comments_map), "targets_count": len(targets),
        },
        "document_outline": outline, "author_scope_and_locks": scope_notes,
        "global_boundary_anchors": global_anchors, "targets": targets,
        "tables": tables_summary, "full_text_blocks": full_text_blocks, "uncertainties": uncertainties,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract E01-E09 rewrite targets from .docx (v2.0)")
    parser.add_argument("--input-dir", help="Explicit input directory")
    parser.add_argument("--input-json", "--case-json", dest="input_json", help="Path to case.json or input.json")
    parser.add_argument("--docx", help="Explicit path to target .docx file")
    parser.add_argument("--config", help="Optional runtime config JSON")
    parser.add_argument("--context-window", type=int, default=2, help="Context paragraph window")
    parser.add_argument("--out", help="Output JSON path (defaults to stdout)")
    args = parser.parse_args()

    window = args.context_window
    if args.config and Path(args.config).is_file():
        cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
        if isinstance(cfg.get("context_window"), int):
            window = cfg["context_window"]

    in_dir = discover_input_dir(args.input_dir, args.input_json)
    in_json = discover_case_json(args.input_json, in_dir)
    payload = extract(in_json, args.docx, window, in_dir)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0 if payload["status"] in ("success", "partial", "成功", "部分完成") else 1


if __name__ == "__main__":
    sys.exit(main())
