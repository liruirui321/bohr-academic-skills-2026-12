#!/usr/bin/env python3
"""
Zero-dependency OpenXML (.docx) candidate & context extractor for ai-53cb5f80 (v2.1.0).

Auto-discovers inputs across [explicit, case_json.parent, /input, /app/input, ./input,
./materials, .] skipping empty or hidden-only directories (e.g. .DS_Store).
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

EXTRACTOR_VERSION = "2.1.0"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_TAG = f"{{{W_NS}}}"

CANDIDATE_ID_RE = re.compile(r"\b([A-Za-z]\d{2}-\d+)\b")
HEADING_TEXT_RE = re.compile(
    r"^(第[一二三四五六七八九十百]+[章节部分]|[一二三四五六七八九十]+[、.．]|"
    r"\d+(?:\.\d+){0,3}\s+\S+|(?:Abstract|Introduction|Methods?|Results?|Discussion|Limitations?|Ethics?|References)\b)"
)
SCOPE_KEYWORDS = (
    "编辑范围", "锁定", "只读", "不可修改", "候选清单", "作者要求", "禁止改写", "仅判断", "Author", "Scope", "Locked",
)
IGNORED_SHADING = {"", "auto", "none", "ffffff", "000000"}
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", "output", "work"}
NON_BREAKING_XML_TAGS = {f"{W_TAG}bookmarkStart", f"{W_TAG}bookmarkEnd", f"{W_TAG}proofErr", f"{W_TAG}permStart", f"{W_TAG}permEnd"}

BOUNDARY_BUCKETS: dict[str, tuple[str, ...]] = {
    "research_design_and_methods": (
        "观察性", "横断面", "队列", "随机对照", "RCT", "自然梯度", "田野", "样本量",
        "未实施", "控制实验", "三级编码", "交叉互证", "单中心", "检索", "observational", "cross-sectional", "cohort",
    ),
    "applicability_and_exclusions": (
        "仅适用", "限于", "外推", "排除", "禁忌", "不适用", "未确立", "不可直接", "适用范围", "亚组", "目标人群", "only applies", "excluded",
    ),
    "limitations_and_caveats": (
        "局限", "不足以证实", "尚不足", "未捕捉", "单生长季", "相关性", "因果关系", "有限样本", "单季", "尚未证实", "limitation",
    ),
    "ethics_and_locks": ("伦理", "知情同意", "脱敏", "去标识", "未成年", "监护人", "只读", "锁定", "不可修改", "严禁", "不得向", "不得为"),
    "definitions_and_constructs": ("定义为", "操作化", "界定", "启发式工具", "不在于", "仅将其作为", "operationalized"),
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
    rpr = r_elem.find(f"{W_TAG}rPr")
    if rpr is None:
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


def extract_table_candidate_map(tables_summary: list[dict[str, Any]], blocks: list[dict[str, Any]]) -> tuple[list[dict[str, str]], set[str]]:
    mappings: list[dict[str, str]] = []
    registry_table_ids: set[str] = set()
    highlighted_table_ids = {b.get("table_id") for b in blocks if b.get("table_id") and b.get("highlights")}
    for tbl in tables_summary:
        tid = tbl["table_id"]
        if tid in highlighted_table_ids:
            continue
        row_matches: list[dict[str, str]] = []
        for row in tbl.get("rows", []):
            if len(row) >= 2 and (m := re.match(r"^([A-Za-z]\d{2}-\d+)$", row[0].strip())):
                snippets = [c.strip() for c in row[1:] if len(c.strip()) >= 4]
                row_matches.append({
                    "candidate_id": m.group(1), "table_id": tid,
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
        low = text.lower()
        for bucket, kws in BOUNDARY_BUCKETS.items():
            if any(kw.lower() in low for kw in kws) and (bucket, blk["location"]) not in seen_anchor_keys:
                seen_anchor_keys.add((bucket, blk["location"]))
                anchors[bucket].append({"location": blk["location"], "section": current_section, "text": text})

    for tbl in tables_summary:
        if any(kw in " ".join(" ".join(r) for r in tbl["rows"]) for kw in SCOPE_KEYWORDS):
            scope_notes.append({"location": tbl["table_id"], "table_rows": tbl["rows"]})
    return outline, scope_notes, block_section_map, anchors


def match_candidate_id(
    text: str, surrounding_text: str, full_para_text: str,
    comments: list[dict[str, str]], table_map: list[dict[str, str]], claimed_ids: set[str],
) -> tuple[str | None, str]:
    for c in comments:
        if (m := CANDIDATE_ID_RE.search(c["text"])) and m.group(1) not in claimed_ids:
            return m.group(1), "comment"
    for candidate_text, source in ((text, "highlight_text"), (surrounding_text, "paragraph_prefix")):
        if (m := CANDIDATE_ID_RE.search(candidate_text)) and m.group(1) not in claimed_ids:
            return m.group(1), source
    hl_norm, para_norm = normalize_ws(text), normalize_ws(full_para_text)
    for row in table_map:
        cid = row["candidate_id"]
        if cid not in claimed_ids and (snip_norm := normalize_ws(row.get("anchor_snippet", ""))):
            if snip_norm in hl_norm or hl_norm in snip_norm or snip_norm in para_norm:
                return cid, "candidate_table"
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


def compute_objective_signals(blk: dict[str, Any], section: str, is_grouped: bool) -> dict[str, bool]:
    text = blk["text"]
    return {
        "has_numbers_or_units": bool(re.search(r"\d+(?:\.\d+)?(?:\s*(?:%|mL|mg|kg|mmHg|m²|m|周|天|年|月|次|例|份|项|路|步))?", text)),
        "has_stats_or_citations": bool(re.search(r"(?:\[\d+\]|et\s+al\.|P\s*[=<>]\s*0\.\d+|SES\s*=|eGFR|δ13C|\(\d{4}\))", text)),
        "in_table_or_lock_context": blk["kind"] == "table_cell_paragraph" or any(kw in section or kw in text for kw in ("只读", "锁定", "伦理")),
        "is_grouped_enumeration": is_grouped,
    }


def build_candidates(
    blocks: list[dict[str, Any]], comments_map: dict[str, dict[str, str]], tables_summary: list[dict[str, Any]],
    input_data: dict[str, Any], case_id: str, context_window: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    uncertainties: list[str] = []
    _, _, block_section_map, _ = build_outline_scope_and_anchors(blocks, tables_summary)
    table_map, table_ids = extract_table_candidate_map(tables_summary, blocks)
    candidates: list[dict[str, Any]] = []
    consumed_hl_keys: set[tuple[int, int]] = set()
    claimed_ids: set[str] = set()

    for grp in input_data.get("candidate_groups") or []:
        gid, anchor = grp.get("id", "").strip(), grp.get("paragraph_anchor", "").strip()
        members = [m.strip() for m in grp.get("members") or [] if m.strip()]
        if not gid:
            continue
        matched = [b for b in blocks if b["text"] and (anchor in b["text"] or (len(members) >= 2 and all(m in b["text"] for m in members[:2])))]
        if not matched:
            uncertainties.append(f"candidate_group {gid} missing anchor '{anchor}' in .docx.")
            continue
        target_blk = matched[0]
        grp_hl_texts, grp_hl_kinds = [], set()
        for hl_idx, hl in enumerate(target_blk["highlights"]):
            ht = hl["text"].strip()
            if not members or any(m in ht or ht in m for m in members):
                consumed_hl_keys.add((target_blk["block_index"], hl_idx))
                grp_hl_texts.append(ht)
                grp_hl_kinds.update(hl["kinds"])
        claimed_ids.add(gid)
        sec = block_section_map.get(target_blk["block_index"], "")
        candidates.append({
            "candidate_id": gid, "id_source": "candidate_group", "is_grouped": True,
            "group_meta": {k: grp.get(k, [] if k == "members" else "") for k in ("scope", "paragraph_anchor", "members", "label_on", "reference_boundary")},
            "location": target_blk["location"], "section": sec, "highlighted_spans": grp_hl_texts or members,
            "highlight_kinds": sorted(grp_hl_kinds), "sentence_or_paragraph": target_blk["text"], "comments": target_blk["comments"],
            "objective_signals": compute_objective_signals(target_blk, sec, True),
            "context": collect_context(blocks, target_blk["block_index"], context_window),
        })

    raw_items: list[dict[str, Any]] = []
    for blk in blocks:
        if blk.get("table_id") in table_ids:
            continue
        bidx, sec = blk["block_index"], block_section_map.get(blk["block_index"], "")
        for hl_idx, hl in enumerate(blk["highlights"]):
            if (bidx, hl_idx) in consumed_hl_keys:
                continue
            hl_comments = [comments_map[cid] for cid in hl.get("comment_ids", []) if cid in comments_map] or blk["comments"]
            prefix = blk["text"][max(0, hl["start"] - 32) : hl["start"] + 32]
            cid, cid_src = match_candidate_id(hl["text"], prefix, blk["text"], hl_comments, table_map, claimed_ids)
            if cid:
                claimed_ids.add(cid)
            raw_items.append({
                "candidate_id": cid, "id_source": cid_src, "is_grouped": False, "location": blk["location"], "section": sec,
                "highlighted_spans": [hl["text"].strip()], "highlight_kinds": hl["kinds"],
                "sentence_or_paragraph": blk["text"], "comments": hl_comments,
                "objective_signals": compute_objective_signals(blk, sec, False), "context": collect_context(blocks, bidx, context_window),
            })

    if not raw_items and not candidates:
        for blk in blocks:
            if blk["comments"] and blk["text"]:
                sec = block_section_map.get(blk["block_index"], "")
                cid, cid_src = match_candidate_id(blk["text"], blk["text"], blk["text"], blk["comments"], table_map, claimed_ids)
                if cid:
                    claimed_ids.add(cid)
                raw_items.append({
                    "candidate_id": cid, "id_source": cid_src if cid else "comment_fallback", "is_grouped": False,
                    "location": blk["location"], "section": sec, "highlighted_spans": [blk["text"]], "highlight_kinds": ["comment_only"],
                    "sentence_or_paragraph": blk["text"], "comments": blk["comments"],
                    "objective_signals": compute_objective_signals(blk, sec, False),
                    "context": collect_context(blocks, blk["block_index"], context_window),
                })

    seq = 1
    for item in raw_items:
        if not item["candidate_id"]:
            while f"{case_id}-{seq}" in claimed_ids:
                seq += 1
            item["candidate_id"] = f"{case_id}-{seq}"
            claimed_ids.add(item["candidate_id"])
            seq += 1
        candidates.append(item)

    candidates.sort(key=lambda c: (int(m.group(1)) if (m := re.search(r"-(\d+)$", c["candidate_id"])) else 999999, c["candidate_id"]))
    return candidates, uncertainties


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
            "source_file": str(docx_path or ""), "source_sha256": None,
            "expected_sha256": expected_sha, "sha256_matched": None,
            "candidates": [], "uncertainties": [f"Target .docx file missing: {docx_path or '(unresolved)'}"],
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
            "source_file": str(docx_path), "source_sha256": actual_sha,
            "expected_sha256": expected_sha, "sha256_matched": sha_matched,
            "candidates": [], "uncertainties": uncertainties + [f"Failed to parse .docx OpenXML: {exc}"],
        }

    blocks, tables_summary = walk_document_blocks(doc_root, comments_map)
    outline, scope_notes, _, global_anchors = build_outline_scope_and_anchors(blocks, tables_summary)
    candidates, group_uncertainties = build_candidates(blocks, comments_map, tables_summary, input_data, case_id, context_window)
    uncertainties.extend(group_uncertainties)

    if not candidates:
        status, status_reason = "cannot_determine", "No highlighted or comment-anchored candidates found in .docx."
        uncertainties.append(status_reason)
    elif group_uncertainties:
        status, status_reason = "partial", f"Extracted {len(candidates)} candidates, but missing candidate_group anchor(s)."
    else:
        status, status_reason = "success", f"Extracted {len(candidates)} candidates and full boundary context cleanly."

    full_text_blocks = [{"location": b["location"], "text": b["text"]} for b in blocks if b["text"]]
    return {
        "extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": status, "status_reason": status_reason,
        "source_file": str(docx_path), "source_sha256": actual_sha, "expected_sha256": expected_sha, "sha256_matched": sha_matched,
        "output_contract": input_data.get("output_contract"), "instruction": input_data.get("instruction", ""),
        "stats": {
            "total_blocks": len(blocks), "non_empty_blocks": len(full_text_blocks),
            "tables_count": len(tables_summary), "comments_count": len(comments_map), "candidates_count": len(candidates),
        },
        "document_outline": outline, "author_scope_and_locks": scope_notes,
        "global_boundary_anchors": global_anchors, "candidates": candidates,
        "tables": tables_summary, "full_text_blocks": full_text_blocks, "uncertainties": uncertainties,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract flagged candidates from .docx (v2.1)")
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
