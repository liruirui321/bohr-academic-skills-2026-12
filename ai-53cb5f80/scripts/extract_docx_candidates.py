#!/usr/bin/env python3
"""
Zero-dependency OpenXML (.docx) candidate & context extractor for ai-53cb5f80 (v2.0.0).

Features:
- Parses Word body paragraphs, tables, yellow/colored highlights (w:highlight / w:shd),
  and native comments (word/comments.xml + commentRangeStart/End).
- Parses candidate-list tables in the manuscript to bind un-commented highlights to IDs.
- Merges contiguous highlighted runs across formatting changes and XML bookmarks/proofErrs.
- Extracts `global_boundary_anchors` (research design, applicability/exclusions,
  limitations/caveats, ethics/locks, definitions) for long-range cross-section checking.
- Applies `input.json` `candidate_groups` collapsing rules and verifies material SHA-256.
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

CANDIDATE_ID_RE = re.compile(r"\b([A-Za-z]\d{2}-\d+)\b")
HEADING_TEXT_RE = re.compile(
    r"^(第[一二三四五六七八九十百]+[章节部分]|"
    r"[一二三四五六七八九十]+[、.．]|"
    r"\d+(?:\.\d+){0,3}\s+\S+|"
    r"(?:Abstract|Introduction|Methods?|Results?|Discussion|Limitations?|Ethics?|References)\b)"
)
SCOPE_KEYWORDS = (
    "编辑范围",
    "锁定",
    "只读",
    "不可修改",
    "候选清单",
    "作者要求",
    "禁止改写",
    "仅判断",
    "Author",
    "Scope",
    "Locked",
)
IGNORED_SHADING = {"", "auto", "none", "ffffff", "000000"}
NON_BREAKING_XML_TAGS = {
    f"{W_TAG}bookmarkStart",
    f"{W_TAG}bookmarkEnd",
    f"{W_TAG}proofErr",
    f"{W_TAG}permStart",
    f"{W_TAG}permEnd",
}

BOUNDARY_BUCKETS: dict[str, tuple[str, ...]] = {
    "research_design_and_methods": (
        "观察性",
        "横断面",
        "队列",
        "随机对照",
        "RCT",
        "自然梯度",
        "田野",
        "样本量",
        "未实施",
        "控制实验",
        "三级编码",
        "交叉互证",
        "单中心",
        "检索",
        "observational",
        "cross-sectional",
        "cohort",
    ),
    "applicability_and_exclusions": (
        "仅适用",
        "限于",
        "外推",
        "排除",
        "禁忌",
        "不适用",
        "未确立",
        "不可直接",
        "适用范围",
        "亚组",
        "目标人群",
        "only applies",
        "excluded",
    ),
    "limitations_and_caveats": (
        "局限",
        "不足以证实",
        "尚不足",
        "未捕捉",
        "单生长季",
        "相关性",
        "因果关系",
        "有限样本",
        "单季",
        "尚未证实",
        "limitation",
    ),
    "ethics_and_locks": (
        "伦理",
        "知情同意",
        "脱敏",
        "去标识",
        "未成年",
        "监护人",
        "只读",
        "锁定",
        "不可修改",
        "严禁",
        "不得向",
        "不得为",
    ),
    "definitions_and_constructs": (
        "定义为",
        "操作化",
        "界定",
        "启发式工具",
        "不在于",
        "仅将其作为",
        "operationalized",
    ),
}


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


def detect_input_json(explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit)
    for candidate in (Path("/input/case.json"), Path("input.json"), Path("/input/input.json")):
        if candidate.exists():
            return candidate
    return None


def resolve_docx_path(
    explicit_docx: str | None,
    input_data: dict[str, Any],
    input_json_path: Path | None,
) -> Path | None:
    if explicit_docx:
        return Path(explicit_docx)

    material = input_data.get("material") or {}
    rel_path = material.get("path") or material.get("filename")
    search_roots: list[Path] = []
    if input_json_path:
        search_roots.append(input_json_path.parent)
    search_roots.extend([Path("/input"), Path("/app/work"), Path(".")])

    if rel_path:
        for root in search_roots:
            candidate = (root / rel_path).resolve()
            if candidate.exists():
                return candidate
        fname = Path(rel_path).name
        for root in search_roots:
            for sub in (root, root / "materials"):
                candidate = (sub / fname).resolve()
                if candidate.exists():
                    return candidate
        return (input_json_path.parent / rel_path) if input_json_path else Path(rel_path)

    for root in search_roots:
        if root.exists():
            found = sorted(root.rglob("*.docx"))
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
        author = w_attr(c_elem, "author")
        date = w_attr(c_elem, "date")
        parts: list[str] = []
        for t_elem in c_elem.findall(f".//{W_TAG}t"):
            if t_elem.text:
                parts.append(t_elem.text)
        comments[cid] = {
            "id": cid,
            "author": author,
            "date": date,
            "text": "".join(parts).strip(),
        }
    return comments


def detect_run_highlight(r_elem: ET.Element) -> tuple[bool, str]:
    rpr = r_elem.find(f"{W_TAG}rPr")
    if rpr is None:
        return False, ""
    hl = rpr.find(f"{W_TAG}highlight")
    if hl is not None:
        val = w_attr(hl, "val").strip().lower()
        if val and val != "none":
            return True, f"highlight:{val}"
    shd = rpr.find(f"{W_TAG}shd")
    if shd is not None:
        fill = w_attr(shd, "fill").strip().lower()
        if fill not in IGNORED_SHADING:
            return True, f"shading:#{fill}"
    return False, ""


def extract_run_text(r_elem: ET.Element) -> str:
    chunks: list[str] = []
    for child in r_elem:
        tag = child.tag
        if tag in (f"{W_TAG}t", f"{W_TAG}delText"):
            if child.text:
                chunks.append(child.text)
        elif tag == f"{W_TAG}tab":
            chunks.append("\t")
        elif tag in (f"{W_TAG}br", f"{W_TAG}cr"):
            chunks.append("\n")
    return "".join(chunks)


def parse_paragraph(
    p_elem: ET.Element,
    comments_map: dict[str, dict[str, str]],
    location: str,
    block_index: int,
    active_comments: set[str],
) -> dict[str, Any]:
    p_style = ""
    ppr = p_elem.find(f"{W_TAG}pPr")
    if ppr is not None:
        ps = ppr.find(f"{W_TAG}pStyle")
        if ps is not None:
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
            cid = w_attr(cref, "id")
            if cid:
                para_comment_ids.add(cid)
        r_text = extract_run_text(r_elem)
        if not r_text:
            return
        start_offset = sum(len(x) for x in full_parts)
        full_parts.append(r_text)
        is_hl, hl_kind = detect_run_highlight(r_elem)
        if is_hl:
            if cur_hl is None:
                cur_hl = {
                    "text": r_text,
                    "start": start_offset,
                    "end": start_offset + len(r_text),
                    "kinds": [hl_kind],
                    "comment_ids": sorted(active_comments),
                }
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
            cid = w_attr(child, "id")
            if cid:
                active_comments.add(cid)
                para_comment_ids.add(cid)
        elif tag == f"{W_TAG}commentRangeEnd":
            cid = w_attr(child, "id")
            active_comments.discard(cid)
        elif tag in NON_BREAKING_XML_TAGS or tag == f"{W_TAG}pPr":
            continue
        elif tag == f"{W_TAG}r":
            process_run(child)
        else:
            sub_runs = child.findall(f".//{W_TAG}r")
            if sub_runs:
                for sub_r in sub_runs:
                    process_run(sub_r)
            else:
                flush_hl()
    flush_hl()

    full_text = "".join(full_parts).strip()
    is_heading = bool(
        p_style.lower().startswith("heading")
        or "标题" in p_style
        or (len(full_text) <= 80 and HEADING_TEXT_RE.match(full_text))
    )
    attached_comments = [
        comments_map[cid]
        for cid in sorted(para_comment_ids, key=lambda x: (len(x), x))
        if cid in comments_map
    ]

    return {
        "block_index": block_index,
        "location": location,
        "kind": "paragraph",
        "style": p_style,
        "is_heading": is_heading,
        "text": full_text,
        "highlights": hl_segments,
        "comments": attached_comments,
    }


def walk_document_blocks(
    doc_root: ET.Element,
    comments_map: dict[str, dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    body = doc_root.find(f"{W_TAG}body")
    if body is None:
        return [], []

    blocks: list[dict[str, Any]] = []
    tables_summary: list[dict[str, Any]] = []
    active_comments: set[str] = set()
    p_counter = 0
    t_counter = 0

    for child in body:
        if child.tag == f"{W_TAG}p":
            p_counter += 1
            blk = parse_paragraph(
                child,
                comments_map,
                location=f"P{p_counter}",
                block_index=len(blocks),
                active_comments=active_comments,
            )
            blocks.append(blk)
        elif child.tag == f"{W_TAG}tbl":
            t_counter += 1
            rows_text: list[list[str]] = []
            for r_idx, tr in enumerate(child.findall(f"{W_TAG}tr"), start=1):
                row_cells: list[str] = []
                for c_idx, tc in enumerate(tr.findall(f"{W_TAG}tc"), start=1):
                    cell_texts: list[str] = []
                    for p_idx, p_elem in enumerate(tc.findall(f"{W_TAG}p"), start=1):
                        blk = parse_paragraph(
                            p_elem,
                            comments_map,
                            location=f"T{t_counter}-R{r_idx}-C{c_idx}-P{p_idx}",
                            block_index=len(blocks),
                            active_comments=active_comments,
                        )
                        blk["kind"] = "table_cell_paragraph"
                        blk["table_id"] = f"T{t_counter}"
                        blocks.append(blk)
                        if blk["text"]:
                            cell_texts.append(blk["text"])
                    row_cells.append("\n".join(cell_texts))
                rows_text.append(row_cells)
            tables_summary.append({"table_id": f"T{t_counter}", "rows": rows_text})

    return blocks, tables_summary


def extract_table_candidate_map(
    tables_summary: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
) -> tuple[list[dict[str, str]], set[str]]:
    """Extract candidate-ID-to-snippet mappings only from dedicated candidate registry tables."""
    mappings: list[dict[str, str]] = []
    registry_table_ids: set[str] = set()
    highlighted_table_ids = {
        b.get("table_id") for b in blocks if b.get("table_id") and b.get("highlights")
    }

    for tbl in tables_summary:
        tid = tbl["table_id"]
        # Never treat a table containing actual highlighted candidate clauses (e.g. C03-1) as a pure registry
        if tid in highlighted_table_ids:
            continue
        row_matches: list[dict[str, str]] = []
        for row in tbl.get("rows", []):
            if len(row) < 2:
                continue
            first_cell = row[0].strip()
            m = re.match(r"^([A-Za-z]\d{2}-\d+)$", first_cell)
            if m:
                cid = m.group(1)
                snippets = [c.strip() for c in row[1:] if len(c.strip()) >= 4]
                row_matches.append(
                    {
                        "candidate_id": cid,
                        "table_id": tid,
                        "row_text": " | ".join(cell.strip() for cell in row if cell.strip()),
                        "anchor_snippet": max(snippets, key=len) if snippets else "",
                    }
                )
        if len(row_matches) >= 2:
            registry_table_ids.add(tid)
            mappings.extend(row_matches)
    return mappings, registry_table_ids


def build_outline_scope_and_anchors(
    blocks: list[dict[str, Any]],
    tables_summary: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, str], dict[str, list[dict[str, str]]]]:
    outline: list[dict[str, Any]] = []
    scope_notes: list[dict[str, Any]] = []
    block_section_map: dict[int, str] = {}
    anchors: dict[str, list[dict[str, str]]] = {k: [] for k in BOUNDARY_BUCKETS}
    seen_anchor_keys: set[tuple[str, str]] = set()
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

        for bucket, kws in BOUNDARY_BUCKETS.items():
            if any(kw.lower() in text.lower() for kw in kws):
                key = (bucket, blk["location"])
                if key not in seen_anchor_keys:
                    seen_anchor_keys.add(key)
                    anchors[bucket].append(
                        {
                            "location": blk["location"],
                            "section": current_section,
                            "text": text,
                        }
                    )

    for tbl in tables_summary:
        flat = " ".join(" ".join(r) for r in tbl["rows"])
        if any(kw in flat for kw in SCOPE_KEYWORDS):
            scope_notes.append({"location": tbl["table_id"], "table_rows": tbl["rows"]})

    return outline, scope_notes, block_section_map, anchors


def match_candidate_id(
    text: str,
    surrounding_text: str,
    full_para_text: str,
    comments: list[dict[str, str]],
    table_map: list[dict[str, str]],
    claimed_ids: set[str],
) -> tuple[str | None, str]:
    for c in comments:
        m = CANDIDATE_ID_RE.search(c["text"])
        if m and m.group(1) not in claimed_ids:
            return m.group(1), "comment"
    for candidate_text, source in ((text, "highlight_text"), (surrounding_text, "paragraph_prefix")):
        m = CANDIDATE_ID_RE.search(candidate_text)
        if m and m.group(1) not in claimed_ids:
            return m.group(1), source

    hl_norm = normalize_ws(text)
    para_norm = normalize_ws(full_para_text)
    for row in table_map:
        cid = row["candidate_id"]
        if cid in claimed_ids:
            continue
        snip_norm = normalize_ws(row.get("anchor_snippet", ""))
        if snip_norm and (snip_norm in hl_norm or hl_norm in snip_norm or snip_norm in para_norm):
            return cid, "candidate_table"
    return None, "inferred_sequential"


def collect_context(blocks: list[dict[str, Any]], center_idx: int, window: int) -> dict[str, list[dict[str, str]]]:
    non_empty = [b for b in blocks if b["text"]]
    pos = next((i for i, b in enumerate(non_empty) if b["block_index"] == center_idx), None)
    if pos is None:
        return {"before": [], "after": []}
    before = [
        {"location": b["location"], "text": b["text"]}
        for b in non_empty[max(0, pos - window) : pos]
    ]
    after = [
        {"location": b["location"], "text": b["text"]}
        for b in non_empty[pos + 1 : pos + 1 + window]
    ]
    return {"before": before, "after": after}


def compute_objective_signals(
    blk: dict[str, Any],
    section: str,
    is_grouped: bool,
) -> dict[str, bool]:
    text = blk["text"]
    has_nums = bool(
        re.search(r"\d+(?:\.\d+)?(?:\s*(?:%|mL|mg|kg|mmHg|m²|m|周|天|年|月|次|例|份|项|路|步))?", text)
    )
    has_stats_or_cite = bool(
        re.search(r"(?:\[\d+\]|et\s+al\.|P\s*[=<>]\s*0\.\d+|SES\s*=|eGFR|δ13C|\(\d{4}\))", text)
    )
    in_lock_or_table = blk["kind"] == "table_cell_paragraph" or any(
        kw in section or kw in text for kw in ("只读", "锁定", "伦理")
    )
    return {
        "has_numbers_or_units": has_nums,
        "has_stats_or_citations": has_stats_or_cite,
        "in_table_or_lock_context": in_lock_or_table,
        "is_grouped_enumeration": is_grouped,
    }


def build_candidates(
    blocks: list[dict[str, Any]],
    comments_map: dict[str, dict[str, str]],
    tables_summary: list[dict[str, Any]],
    input_data: dict[str, Any],
    case_id: str,
    context_window: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    uncertainties: list[str] = []
    _, _, block_section_map, _ = build_outline_scope_and_anchors(blocks, tables_summary)
    table_map, table_ids = extract_table_candidate_map(tables_summary, blocks)

    candidates: list[dict[str, Any]] = []
    consumed_hl_keys: set[tuple[int, int]] = set()
    claimed_ids: set[str] = set()

    # Step A: Fold candidate_groups defined in input.json first
    for grp in input_data.get("candidate_groups") or []:
        gid = grp.get("id", "").strip()
        anchor = grp.get("paragraph_anchor", "").strip()
        members = [m.strip() for m in grp.get("members") or [] if m.strip()]
        if not gid:
            continue
        matched_blocks = [
            b for b in blocks if b["text"] and (anchor in b["text"] or all(m in b["text"] for m in members[:2]))
        ]
        if not matched_blocks:
            uncertainties.append(f"candidate_group {gid} 未在文档中找到锚点 '{anchor}'。")
            continue

        target_blk = matched_blocks[0]
        grp_hl_texts: list[str] = []
        grp_hl_kinds: set[str] = set()
        for hl_idx, hl in enumerate(target_blk["highlights"]):
            ht = hl["text"].strip()
            if not members or any(m in ht or ht in m for m in members):
                consumed_hl_keys.add((target_blk["block_index"], hl_idx))
                grp_hl_texts.append(ht)
                grp_hl_kinds.update(hl["kinds"])

        claimed_ids.add(gid)
        sec = block_section_map.get(target_blk["block_index"], "")
        candidates.append(
            {
                "candidate_id": gid,
                "id_source": "candidate_group",
                "is_grouped": True,
                "group_meta": {
                    "scope": grp.get("scope", ""),
                    "paragraph_anchor": anchor,
                    "members": grp.get("members", []),
                    "label_on": grp.get("label_on", ""),
                    "reference_boundary": grp.get("reference_boundary", ""),
                },
                "location": target_blk["location"],
                "section": sec,
                "highlighted_spans": grp_hl_texts or members,
                "highlight_kinds": sorted(grp_hl_kinds),
                "sentence_or_paragraph": target_blk["text"],
                "comments": target_blk["comments"],
                "objective_signals": compute_objective_signals(target_blk, sec, True),
                "context": collect_context(blocks, target_blk["block_index"], context_window),
            }
        )

    # Step B: Collect remaining ungrouped highlights (skipping highlights inside candidate registry tables themselves)
    raw_items: list[dict[str, Any]] = []
    for blk in blocks:
        if blk.get("table_id") in table_ids:
            continue
        bidx = blk["block_index"]
        sec = block_section_map.get(bidx, "")
        for hl_idx, hl in enumerate(blk["highlights"]):
            if (bidx, hl_idx) in consumed_hl_keys:
                continue
            hl_comments = [
                comments_map[cid] for cid in hl.get("comment_ids", []) if cid in comments_map
            ] or blk["comments"]
            prefix_slice = blk["text"][max(0, hl["start"] - 32) : hl["start"] + 32]
            cid, cid_src = match_candidate_id(
                hl["text"], prefix_slice, blk["text"], hl_comments, table_map, claimed_ids
            )
            if cid:
                claimed_ids.add(cid)
            raw_items.append(
                {
                    "candidate_id": cid,
                    "id_source": cid_src,
                    "is_grouped": False,
                    "location": blk["location"],
                    "section": sec,
                    "highlighted_spans": [hl["text"].strip()],
                    "highlight_kinds": hl["kinds"],
                    "sentence_or_paragraph": blk["text"],
                    "comments": hl_comments,
                    "objective_signals": compute_objective_signals(blk, sec, False),
                    "context": collect_context(blocks, bidx, context_window),
                }
            )

    if not raw_items and not candidates:
        for blk in blocks:
            if blk["comments"] and blk["text"]:
                sec = block_section_map.get(blk["block_index"], "")
                cid, cid_src = match_candidate_id(
                    blk["text"], blk["text"], blk["text"], blk["comments"], table_map, claimed_ids
                )
                if cid:
                    claimed_ids.add(cid)
                raw_items.append(
                    {
                        "candidate_id": cid,
                        "id_source": cid_src if cid else "comment_fallback",
                        "is_grouped": False,
                        "location": blk["location"],
                        "section": sec,
                        "highlighted_spans": [blk["text"]],
                        "highlight_kinds": ["comment_only"],
                        "sentence_or_paragraph": blk["text"],
                        "comments": blk["comments"],
                        "objective_signals": compute_objective_signals(blk, sec, False),
                        "context": collect_context(blocks, blk["block_index"], context_window),
                    }
                )

    seq = 1
    for item in raw_items:
        if not item["candidate_id"]:
            while f"{case_id}-{seq}" in claimed_ids:
                seq += 1
            item["candidate_id"] = f"{case_id}-{seq}"
            claimed_ids.add(item["candidate_id"])
            seq += 1
        candidates.append(item)

    def sort_key(c: dict[str, Any]) -> tuple[int, str]:
        m = re.search(r"-(\d+)$", c["candidate_id"])
        return (int(m.group(1)) if m else 999999, c["candidate_id"])

    candidates.sort(key=sort_key)
    return candidates, uncertainties


def extract(
    input_json_path: Path | None,
    explicit_docx: str | None,
    context_window: int,
) -> dict[str, Any]:
    input_data: dict[str, Any] = {}
    if input_json_path and input_json_path.exists():
        input_data = json.loads(input_json_path.read_text(encoding="utf-8"))

    case_id = str(input_data.get("case_id") or "UNKNOWN")
    docx_path = resolve_docx_path(explicit_docx, input_data, input_json_path)

    if docx_path is None or not docx_path.exists():
        return {
            "extractor_version": EXTRACTOR_VERSION,
            "case_id": case_id,
            "status": "失败",
            "source_file": str(docx_path) if docx_path else "",
            "source_sha256": None,
            "expected_sha256": (input_data.get("material") or {}).get("sha256"),
            "sha256_matched": None,
            "candidates": [],
            "uncertainties": [f"未找到目标 Word 文件: {docx_path or '(未解析到路径)'}"],
        }

    actual_sha256 = compute_sha256(docx_path)
    expected_sha256 = (input_data.get("material") or {}).get("sha256")
    sha256_matched = (actual_sha256 == expected_sha256) if expected_sha256 else None
    uncertainties: list[str] = []
    if sha256_matched is False:
        uncertainties.append(
            f"SHA-256 与 input.json 不一致: expected={expected_sha256}, actual={actual_sha256}"
        )

    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError("缺少 word/document.xml")
            comments_map = parse_comments(zf)
            doc_root = ET.fromstring(zf.read("word/document.xml"))
    except (zipfile.BadZipFile, ET.ParseError, ValueError) as exc:
        return {
            "extractor_version": EXTRACTOR_VERSION,
            "case_id": case_id,
            "status": "失败",
            "source_file": str(docx_path),
            "source_sha256": actual_sha256,
            "expected_sha256": expected_sha256,
            "sha256_matched": sha256_matched,
            "candidates": [],
            "uncertainties": uncertainties + [f"无法解析 .docx OpenXML 结构: {exc}"],
        }

    blocks, tables_summary = walk_document_blocks(doc_root, comments_map)
    outline, scope_notes, _, global_anchors = build_outline_scope_and_anchors(blocks, tables_summary)
    candidates, group_uncertainties = build_candidates(
        blocks, comments_map, tables_summary, input_data, case_id, context_window
    )
    uncertainties.extend(group_uncertainties)

    status = "成功" if candidates else "无法判断"
    if not candidates:
        uncertainties.append("文档中未检测到黄色高亮或原生批注锚定候选。")

    full_text_blocks = [
        {"location": b["location"], "text": b["text"]} for b in blocks if b["text"]
    ]

    return {
        "extractor_version": EXTRACTOR_VERSION,
        "case_id": case_id,
        "status": status,
        "source_file": str(docx_path),
        "source_sha256": actual_sha256,
        "expected_sha256": expected_sha256,
        "sha256_matched": sha256_matched,
        "output_contract": input_data.get("output_contract"),
        "instruction": input_data.get("instruction", ""),
        "stats": {
            "total_blocks": len(blocks),
            "non_empty_blocks": len(full_text_blocks),
            "tables_count": len(tables_summary),
            "comments_count": len(comments_map),
            "candidates_count": len(candidates),
        },
        "document_outline": outline,
        "author_scope_and_locks": scope_notes,
        "global_boundary_anchors": global_anchors,
        "candidates": candidates,
        "tables": tables_summary,
        "full_text_blocks": full_text_blocks,
        "uncertainties": uncertainties,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract flagged candidates from .docx (v2.0)")
    parser.add_argument("--input-json", help="Path to case.json or input.json")
    parser.add_argument("--docx", help="Explicit path to target .docx file")
    parser.add_argument("--config", help="Optional runtime config JSON")
    parser.add_argument("--context-window", type=int, default=2, help="Context paragraph window")
    parser.add_argument("--out", help="Output JSON path (defaults to stdout)")
    args = parser.parse_args()

    window = args.context_window
    if args.config and Path(args.config).exists():
        cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
        if isinstance(cfg.get("context_window"), int):
            window = cfg["context_window"]

    input_json_path = detect_input_json(args.input_json)
    payload = extract(input_json_path, args.docx, window)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)

    return 0 if payload["status"] in ("成功", "部分完成") else 1


if __name__ == "__main__":
    sys.exit(main())
