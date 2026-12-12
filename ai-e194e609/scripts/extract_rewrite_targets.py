#!/usr/bin/env python3
"""
Zero-dependency OpenXML (.docx) target & factual-anchor extractor for ai-e194e609 (v2.2.0).

Auto-discovers inputs across [explicit, case_json.parent, /input, /app/input, ./input,
./materials, .] skipping empty or hidden-only dirs (.DS_Store, ._*). Extracts E01-E09 targets,
exact numbers/units, statistical tests, technical codes, citations, [LOCKED] spans,
epistemic/hedge/negation markers, observational context flags, --md-out audit ledger, and
optional symmetric result.json (--emit-result).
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

EXTRACTOR_VERSION = "2.2.0"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_TAG = f"{{{W_NS}}}"

TARGET_ID_RE = re.compile(r"(?<![A-Za-z0-9])(E\d{2})(?![A-Za-z0-9])")
HEADING_TEXT_RE = re.compile(
    r"^(第[一二三四五六七八九十百]+[章节部分]|[一二三四五六七八九十]+[、.．]|"
    r"\d+(?:\.\d+){0,3}\s+\S+|(?:Abstract|Introduction|Methods?|Results?|Discussion|Limitations?|Ethics?|References)\b)"
)
SCOPE_KEYWORDS = ("编辑范围", "编辑要求", "锁定", "只读", "不可修改", "未编号段落", "作者要求", "保真", "Author", "Scope", "Locked")
IGNORED_SHADING = {"", "auto", "none", "ffffff", "000000"}
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", ".venv", "venv", "node_modules", "output", "work"}
NON_BREAKING_XML_TAGS = {f"{W_TAG}bookmarkStart", f"{W_TAG}bookmarkEnd", f"{W_TAG}proofErr", f"{W_TAG}permStart", f"{W_TAG}permEnd"}
BOUNDARY_BUCKETS: dict[str, tuple[str, ...]] = {
    "research_design_and_methods": ("概念方案", "拟验证", "待冻结", "未开展", "观察性", "零模型", "随机对照", "控制实验", "样本", "样带", "proposed", "planned", "self-reported", "interactional", "constructed example"),
    "applicability_and_exclusions": ("仅适用", "限于", "外推", "例外", "排除", "不适用", "适用范围", "limited to", "cannot be generalized", "exception"),
    "limitations_and_caveats": ("局限", "尚不足", "未证实", "有待", "初步", "limitation", "preliminary", "exploratory"),
    "ethics_and_locks": ("只读", "锁定", "不可修改", "未编号段落", "验收条件", "伦理", "[LOCKED]", "【锁定】"),
    "definitions_and_constructs": ("定义为", "界定", "机制解释", "code-switching", "operationalized"),
}

UNIT_PAT = r"(?:%|‰|m/s|mm/s|mL/min/1\.73m²|mmHg|MPa|kPa|kW|MW|Hz|kHz|MHz|dB|mm|cm|km|m²|m|kg|g|mg|°C|°|h|min|周|天|年|月|次|例|份|项|个|种|阶段)"
NUMBER_UNIT_RE = re.compile(rf"(?<![A-Za-zδΔαβγ0-9])(-?\d+(?:\.\d+)?(?:\s*[–-]\s*-?\d+(?:\.\d+)?)?(?:\s*{UNIT_PAT})?)(?![A-Za-z0-9])")
STAT_TEST_RE = re.compile(r"(?:(?:R²|R2|SES|HR|OR|RR|d|t|z|F(?:\(\d+,\s*\d+\))?|P|p)\s*[=<>≤≥]\s*-?\d+(?:\.\d+)?|95%\s*CI)")
TECH_CODE_RE = re.compile(r"\b(?:IP\d{2}|OD\d{3}|[δΔ]13C|CO2|N2O|CH4)\b")
CITATION_RE = re.compile(r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+|\s+et\s+al\.)?,\s*\d{4}[a-z]?(?:;\s*[A-Z][A-Za-z\-]+[^)]*\d{4}[a-z]?)*\))")
LOCKED_SPAN_RE = re.compile(r"(?:\[LOCKED\]\s*(.*?)\s*\[/LOCKED\]|【锁定】\s*(.*?)\s*【/锁定】)", re.DOTALL)
EPISTEMIC_MARKERS = (
    "概念方案", "拟验证", "拟开展", "拟于", "拟在", "拟设", "待冻结", "待验证", "尚待", "暂定",
    "未开展", "尚未开展", "计划", "构造示例", "仅作示例", "自述", "自我报告", "初步",
    "proposed", "planned", "to be verified", "to be tested", "pending", "not yet implemented",
    "constructed example", "illustrative example", "hypothetical", "self-reported", "perceived",
)
HEDGE_QUALIFIERS = (
    "indiscriminately", "necessarily", "directly", "uniformly", "may", "might", "could", "suggests",
    "appears to", "preliminary", "tentative", "within this sample", "随意", "必然", "直接", "可能", "尚", "有限", "初步", "仅", "暂定",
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
        return d.is_dir() and any(not p.name.startswith(".") and p.name not in IGNORED_DIRS for p in d.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit).resolve()
    if case_json and str(case_json).strip() and (cp := Path(case_json)).exists() and cp.parent.is_dir():
        return cp.parent.resolve()
    return next((c.resolve() for c in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(c)), Path(".").resolve())


def discover_case_json(explicit: Path | str | None = None, input_dir: Path | str | None = None) -> Path | None:
    """Locate case.json or input.json across standard Harbor and fallback locations."""
    if explicit and str(explicit).strip() and Path(explicit).is_file():
        return Path(explicit).resolve()
    cands = [Path(input_dir)] if (input_dir and str(input_dir).strip() and _has_visible_files(Path(input_dir))) else []
    cands.extend(d for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(d))
    return next((p.resolve() for d in cands for n in ("case.json", "input.json") if (p := d / n).is_file() and not p.name.startswith(".")), None)


def resolve_docx_path(explicit_docx: str | None, input_data: dict[str, Any], input_json_path: Path | None, input_dir: Path | None = None) -> Path | None:
    if explicit_docx:
        return Path(explicit_docx)
    mat = input_data.get("material") if isinstance(input_data.get("material"), dict) else {}
    rel_path = mat.get("path") or mat.get("filename")
    roots = [r for r in (input_json_path.parent if input_json_path else None, input_dir) if r is not None]
    seen = {r.resolve() for r in roots if r.exists()}
    for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path("/app/work"), Path(".")):
        if _has_visible_files(d) and d.resolve() not in seen:
            roots.append(d); seen.add(d.resolve())
    if rel_path:
        fname = Path(str(rel_path)).name
        for cand in [*(r / str(rel_path) for r in roots), *(sub / fname for r in roots for sub in (r, r / "materials"))]:
            if (rc := cand.resolve()).is_file() and not rc.name.startswith("."):
                return rc
        return (input_json_path.parent / str(rel_path)) if input_json_path else Path(str(rel_path))
    for root in roots:
        if root.is_dir() and (found := sorted(p for p in root.rglob("*.docx") if p.is_file() and not p.name.startswith(".") and not any(part.startswith(".") or part in IGNORED_DIRS for part in p.relative_to(root).parts))):
            return found[0]
    return None


def parse_comments(zf: zipfile.ZipFile) -> dict[str, dict[str, str]]:
    if "word/comments.xml" not in zf.namelist():
        return {}
    root = ET.fromstring(zf.read("word/comments.xml"))
    return {cid: {"id": cid, "author": w_attr(ce, "author"), "date": w_attr(ce, "date"), "text": "".join(t.text for t in ce.findall(f".//{W_TAG}t") if t.text).strip()} for ce in root.findall(f".//{W_TAG}comment") if (cid := w_attr(ce, "id")) is not None}


def detect_run_highlight(r_elem: ET.Element) -> tuple[bool, str]:
    if (rpr := r_elem.find(f"{W_TAG}rPr")) is None:
        return False, ""
    if (hl := rpr.find(f"{W_TAG}highlight")) is not None and (val := w_attr(hl, "val").strip().lower()) and val != "none":
        return True, f"highlight:{val}"
    if (shd := rpr.find(f"{W_TAG}shd")) is not None and (fill := w_attr(shd, "fill").strip().lower()) not in IGNORED_SHADING:
        return True, f"shading:#{fill}"
    return False, ""


def extract_run_text(r_elem: ET.Element) -> str:
    return "".join(ch.text if (ch.tag in (f"{W_TAG}t", f"{W_TAG}delText") and ch.text) else ("\t" if ch.tag == f"{W_TAG}tab" else ("\n" if ch.tag in (f"{W_TAG}br", f"{W_TAG}cr") else "")) for ch in r_elem)


def parse_paragraph(p_elem: ET.Element, comments_map: dict[str, dict[str, str]], location: str, block_index: int, active_comments: set[str]) -> dict[str, Any]:
    p_style = w_attr(ps, "val") if ((ppr := p_elem.find(f"{W_TAG}pPr")) is not None and (ps := ppr.find(f"{W_TAG}pStyle")) is not None) else ""
    full_parts, hl_segments, para_cids, cur_hl = [], [], set(active_comments), None

    def flush_hl() -> None:
        nonlocal cur_hl
        if cur_hl is not None and cur_hl["text"].strip():
            hl_segments.append(cur_hl)
        cur_hl = None

    def process_run(r_elem: ET.Element) -> None:
        nonlocal cur_hl
        para_cids.update(cid for cref in r_elem.findall(f".//{W_TAG}commentReference") if (cid := w_attr(cref, "id")))
        if not (r_text := extract_run_text(r_elem)):
            return
        start = sum(len(x) for x in full_parts)
        full_parts.append(r_text)
        is_hl, hl_kind = detect_run_highlight(r_elem)
        if not is_hl:
            return flush_hl()
        if cur_hl is None:
            cur_hl = {"text": r_text, "start": start, "end": start + len(r_text), "kinds": [hl_kind], "comment_ids": sorted(active_comments)}
        else:
            cur_hl["text"] += r_text; cur_hl["end"] = start + len(r_text)
            if hl_kind not in cur_hl["kinds"]: cur_hl["kinds"].append(hl_kind)
            cur_hl["comment_ids"] = sorted(set(cur_hl["comment_ids"]) | active_comments)

    for ch in p_elem:
        if ch.tag == f"{W_TAG}commentRangeStart" and (cid := w_attr(ch, "id")):
            active_comments.add(cid); para_cids.add(cid)
        elif ch.tag == f"{W_TAG}commentRangeEnd":
            active_comments.discard(w_attr(ch, "id"))
        elif ch.tag in NON_BREAKING_XML_TAGS or ch.tag == f"{W_TAG}pPr":
            continue
        elif ch.tag == f"{W_TAG}r":
            process_run(ch)
        elif sub_runs := ch.findall(f".//{W_TAG}r"):
            for sr in sub_runs: process_run(sr)
        else:
            flush_hl()
    flush_hl()
    full_text = "".join(full_parts).strip()
    is_heading = bool(p_style.lower().startswith("heading") or "标题" in p_style or (len(full_text) <= 80 and HEADING_TEXT_RE.match(full_text)))
    attached = [comments_map[cid] for cid in sorted(para_cids, key=lambda x: (len(x), x)) if cid in comments_map]
    return {"block_index": block_index, "location": location, "kind": "paragraph", "style": p_style, "is_heading": is_heading, "text": full_text, "highlights": hl_segments, "comments": attached}


def walk_document_blocks(doc_root: ET.Element, comments_map: dict[str, dict[str, str]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if (body := doc_root.find(f"{W_TAG}body")) is None:
        return [], []
    blocks, tables_summary, active_comments, p_cnt, t_cnt = [], [], set(), 0, 0
    for ch in body:
        if ch.tag == f"{W_TAG}p":
            p_cnt += 1
            blocks.append(parse_paragraph(ch, comments_map, f"P{p_cnt}", len(blocks), active_comments))
        elif ch.tag == f"{W_TAG}tbl":
            t_cnt += 1
            rows_text: list[list[str]] = []
            for r_i, tr in enumerate(ch.findall(f"{W_TAG}tr"), 1):
                row_cells: list[str] = []
                for c_i, tc in enumerate(tr.findall(f"{W_TAG}tc"), 1):
                    ctexts = []
                    for p_i, pe in enumerate(tc.findall(f"{W_TAG}p"), 1):
                        blk = parse_paragraph(pe, comments_map, f"T{t_cnt}-R{r_i}-C{c_i}-P{p_i}", len(blocks), active_comments)
                        blk["kind"], blk["table_id"] = "table_cell_paragraph", f"T{t_cnt}"
                        blocks.append(blk)
                        if blk["text"]: ctexts.append(blk["text"])
                    row_cells.append("\n".join(ctexts))
                rows_text.append(row_cells)
            tables_summary.append({"table_id": f"T{t_cnt}", "rows": rows_text})
    return blocks, tables_summary


def extract_table_target_map(tables_summary: list[dict[str, Any]], blocks: list[dict[str, Any]]) -> tuple[list[dict[str, str]], set[str]]:
    mappings, reg_tids = [], set()
    hl_tids = {b.get("table_id") for b in blocks if b.get("table_id") and b.get("highlights")}
    for tbl in tables_summary:
        if (tid := tbl["table_id"]) in hl_tids:
            continue
        rm = []
        for row in tbl.get("rows", []):
            if len(row) >= 2 and (m := re.match(r"^(E\d{2})$", row[0].strip())):
                snips = [c.strip() for c in row[1:] if len(c.strip()) >= 4]
                rm.append({"target_id": m.group(1), "table_id": tid, "row_text": " | ".join(c.strip() for c in row if c.strip()), "anchor_snippet": max(snips, key=len) if snips else ""})
        if len(rm) >= 2:
            reg_tids.add(tid); mappings.extend(rm)
    return mappings, reg_tids


def build_outline_scope_and_anchors(blocks: list[dict[str, Any]], tables_summary: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, str], dict[str, list[dict[str, str]]]]:
    outline, scope_notes, sec_map, seen = [], [], {}, set()
    anchors: dict[str, list[dict[str, str]]] = {k: [] for k in BOUNDARY_BUCKETS}
    cur_sec = "(文档开头)"
    for blk in blocks:
        txt = blk["text"]
        if not txt:
            sec_map[blk["block_index"]] = cur_sec; continue
        if blk["is_heading"] and blk["kind"] == "paragraph":
            cur_sec = txt; outline.append({"location": blk["location"], "heading": txt})
        sec_map[blk["block_index"]] = cur_sec
        if any(kw in txt for kw in SCOPE_KEYWORDS) and not blk["highlights"]:
            scope_notes.append({"location": blk["location"], "text": txt})
        low = txt.lower()
        for bkt, kws in BOUNDARY_BUCKETS.items():
            if any(kw.lower() in low for kw in kws) and (bkt, blk["location"]) not in seen:
                seen.add((bkt, blk["location"])); anchors[bkt].append({"location": blk["location"], "section": cur_sec, "text": txt})
    for tbl in tables_summary:
        if any(kw in " ".join(" ".join(r) for r in tbl["rows"]) for kw in SCOPE_KEYWORDS):
            scope_notes.append({"location": tbl["table_id"], "table_rows": tbl["rows"]})
    return outline, scope_notes, sec_map, anchors


def detect_language(text: str) -> str:
    cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", text))
    return "en" if (len(re.findall(r"[A-Za-z]", text)) > cjk_cnt * 2 and cjk_cnt <= 3) else "zh"


def compute_fact_anchors(text: str, target_id: str) -> dict[str, Any]:
    cleaned = TARGET_ID_RE.sub("", re.sub(rf"^[\[\(【]?\s*{re.escape(target_id)}\s*[\]\)】]?[:：｜\s-]*", "", text.strip()))
    citations = list(dict.fromkeys(CITATION_RE.findall(text)))
    tech_codes = list(dict.fromkeys(TECH_CODE_RE.findall(cleaned)))
    no_cites = TECH_CODE_RE.sub(" ", CITATION_RE.sub(" ", cleaned))
    stats = list(dict.fromkeys(m.group(0).strip() for m in STAT_TEST_RE.finditer(no_cites)))
    numbers = list(dict.fromkeys(m.group(0).strip() for m in NUMBER_UNIT_RE.finditer(no_cites) if m.group(0).strip()))
    locked = [g1 or g2 for g1, g2 in LOCKED_SPAN_RE.findall(text) if (g1 or g2).strip()]
    low = text.lower()
    hedges = [h for h in HEDGE_QUALIFIERS if (re.search(rf"(?<![a-z]){re.escape(h)}(?![a-z])", low) if h.isascii() else h in low)]
    return {
        "detected_language": detect_language(text),
        "numbers_and_units": numbers,
        "statistical_tests": stats,
        "technical_codes": tech_codes,
        "citations": citations,
        "locked_spans": locked,
        "epistemic_status_markers": [m for m in EPISTEMIC_MARKERS if m.lower() in low],
        "hedge_qualifiers": hedges,
        "comparison_negation_markers": [m for m in COMPARISON_NEGATION_MARKERS if m.lower() in low],
        "de_causalize_cues": [c for c in ("双重驱动", "驱动下") if c in text],
    }


def compute_factual_anchor_diff(orig_text: str, rep_text: str, fa: dict[str, Any]) -> dict[str, Any]:
    """Compare factual anchors between original_paragraph and replacement_text for side-by-side audit."""
    rep_fa = compute_fact_anchors(rep_text, "")
    orig_nums = {m for t in fa.get("numbers_and_units", []) for m in re.findall(r"\d+(?:\.\d+)?", t)}
    allowed_orig_nums = orig_nums | set(re.findall(r"\d+(?:\.\d+)?", orig_text))
    rep_nums = {m for t in rep_fa.get("numbers_and_units", []) for m in re.findall(r"\d+(?:\.\d+)?", t)}
    dropped_nums = sorted(orig_nums - rep_nums)
    added_nums = sorted(rep_nums - allowed_orig_nums)
    unit_drifts = []
    for tok in fa.get("numbers_and_units", []):
        if (m := re.match(rf"^(-?\d+(?:\.\d+)?)\s*({UNIT_PAT})$", tok)) and m.group(1) in rep_text:
            if not re.search(rf"{re.escape(m.group(1))}\s*{re.escape(m.group(2))}", rep_text):
                unit_drifts.append(tok)
    rep_n = normalize_ws(rep_text)
    dropped_cites = [c for c in fa.get("citations", []) if normalize_ws(c) not in rep_n]
    dropped_codes = [c for c in fa.get("technical_codes", []) if c not in rep_text]
    dropped_locks = [l for l in fa.get("locked_spans", []) if normalize_ws(l) not in rep_n]
    dropped_stats = [s for s in fa.get("statistical_tests", []) if normalize_ws(s) not in rep_n]
    return {
        "conserved": not (dropped_nums or unit_drifts or dropped_cites or dropped_codes or dropped_locks or dropped_stats),
        "dropped_numbers": dropped_nums, "added_ungrounded_numbers": added_nums,
        "unit_or_quantity_drift": unit_drifts, "dropped_statistical_tests": dropped_stats,
        "dropped_technical_codes": dropped_codes, "dropped_citations": dropped_cites,
        "dropped_locked_spans": dropped_locks,
    }


def match_target_id(text: str, full_para: str, comments: list[dict[str, str]], table_map: list[dict[str, str]], claimed: set[str]) -> tuple[str | None, str]:
    for c in comments:
        if (m := TARGET_ID_RE.search(c["text"])) and m.group(1) not in claimed: return m.group(1), "comment"
    for src_t, src_n in ((full_para, "paragraph_tag"), (text, "highlight_text")):
        if (m := TARGET_ID_RE.search(src_t)) and m.group(1) not in claimed: return m.group(1), src_n
    hl_n, p_n = normalize_ws(text), normalize_ws(full_para)
    for row in table_map:
        if (eid := row["target_id"]) not in claimed and (sn := normalize_ws(row.get("anchor_snippet", ""))) and (sn in hl_n or hl_n in sn or sn in p_n):
            return eid, "target_table"
    return None, "inferred_sequential"


def collect_context(blocks: list[dict[str, Any]], center_idx: int, window: int) -> dict[str, list[dict[str, str]]]:
    ne = [b for b in blocks if b["text"]]
    pos = next((i for i, b in enumerate(ne) if b["block_index"] == center_idx), None)
    return {"before": [], "after": []} if pos is None else {"before": [{"location": b["location"], "text": b["text"]} for b in ne[max(0, pos - window):pos]], "after": [{"location": b["location"], "text": b["text"]} for b in ne[pos + 1:pos + 1 + window]]}


def build_targets(blocks: list[dict[str, Any]], comments_map: dict[str, dict[str, str]], tables_summary: list[dict[str, Any]], context_window: int) -> list[dict[str, Any]]:
    _, _, sec_map, _ = build_outline_scope_and_anchors(blocks, tables_summary)
    table_map, table_ids = extract_table_target_map(tables_summary, blocks)
    raw_items, claimed = [], set()
    for blk in blocks:
        if blk.get("table_id") in table_ids:
            continue
        bidx, sec = blk["block_index"], sec_map.get(blk["block_index"], "")
        if blk["highlights"]:
            hl_texts = [hl["text"].strip() for hl in blk["highlights"] if hl["text"].strip()]
            hl_kinds = sorted({k for hl in blk["highlights"] for k in hl["kinds"]})
            attached = [comments_map[cid] for cid in sorted({c for hl in blk["highlights"] for c in hl.get("comment_ids", [])}) if cid in comments_map] or blk["comments"]
            tid, tid_src = match_target_id(" ".join(hl_texts), blk["text"], attached, table_map, claimed)
            if tid: claimed.add(tid)
            raw_items.append({"target_id": tid, "id_source": tid_src, "location": blk["location"], "section": sec, "original_paragraph": blk["text"], "highlighted_spans": hl_texts, "highlight_kinds": hl_kinds, "comments": attached, "context": collect_context(blocks, bidx, context_window)})
        elif blk["comments"] and blk["text"]:
            tid, tid_src = match_target_id(blk["text"], blk["text"], blk["comments"], table_map, claimed)
            if tid: claimed.add(tid)
            raw_items.append({"target_id": tid, "id_source": tid_src, "location": blk["location"], "section": sec, "original_paragraph": blk["text"], "highlighted_spans": [blk["text"]], "highlight_kinds": ["comment_only"], "comments": blk["comments"], "context": collect_context(blocks, bidx, context_window)})
    seq = 1
    for item in raw_items:
        if not item["target_id"]:
            while f"E{seq:02d}" in claimed: seq += 1
            item["target_id"] = f"E{seq:02d}"; claimed.add(item["target_id"]); seq += 1
        item["fact_anchors"] = compute_fact_anchors(item["original_paragraph"], item["target_id"])
    raw_items.sort(key=lambda x: x["target_id"])
    return raw_items


def load_json_dict(path: Path, label: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"Corrupt {label} ({path.name}): {exc}"
    return (obj, None) if isinstance(obj, dict) else (None, f"Invalid {label} ({path.name}): root must be a JSON object")


def extract(input_json_path: Path | None, explicit_docx: str | None = None, context_window: int = 2, input_dir: Path | None = None, config_warnings: list[str] | None = None) -> dict[str, Any]:
    input_data, json_errs = {}, []
    if input_json_path and input_json_path.is_file():
        loaded, jerr = load_json_dict(input_json_path, input_json_path.name)
        if jerr: json_errs.append(jerr)
        elif loaded is not None: input_data = loaded
    case_id = str(input_data.get("case_id") or (input_dir.name if input_dir else "UNKNOWN"))
    if json_errs:
        return {"extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": "failed", "status_reason": "; ".join(json_errs), "source_file": "", "source_sha256": None, "expected_sha256": None, "sha256_matched": None, "targets": [], "parse_warnings": list(config_warnings or []), "uncertainties": json_errs + list(config_warnings or [])}

    docx_path = resolve_docx_path(explicit_docx, input_data, input_json_path, input_dir)
    mat = input_data.get("material") if isinstance(input_data.get("material"), dict) else {}
    expected_sha = mat.get("sha256")
    if docx_path is None or not docx_path.is_file():
        return {"extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": "failed", "status_reason": f"Target .docx not found: {docx_path or '(unresolved)'}", "source_file": str(docx_path or ""), "source_sha256": None, "expected_sha256": expected_sha, "sha256_matched": None, "targets": [], "uncertainties": [f"Target .docx file missing: {docx_path or '(unresolved)'}"]}

    actual_sha = compute_sha256(docx_path)
    sha_matched = (actual_sha == expected_sha) if expected_sha else None
    uncertainties = [f"SHA-256 mismatch: expected={expected_sha}, actual={actual_sha}"] if sha_matched is False else []
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            if "word/document.xml" not in zf.namelist(): raise ValueError("Missing word/document.xml")
            comments_map, doc_root = parse_comments(zf), ET.fromstring(zf.read("word/document.xml"))
    except (zipfile.BadZipFile, ET.ParseError, ValueError) as exc:
        return {"extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": "failed", "status_reason": f"Corrupt or invalid .docx OpenXML: {exc}", "source_file": str(docx_path), "source_sha256": actual_sha, "expected_sha256": expected_sha, "sha256_matched": sha_matched, "targets": [], "uncertainties": uncertainties + [f"Failed to parse .docx OpenXML: {exc}"]}

    blocks, tables_summary = walk_document_blocks(doc_root, comments_map)
    outline, scope_notes, _, global_anchors = build_outline_scope_and_anchors(blocks, tables_summary)
    targets = build_targets(blocks, comments_map, tables_summary, context_window)
    obs_locs = [a["location"] for a in global_anchors.get("research_design_and_methods", []) + global_anchors.get("limitations_and_caveats", []) if any(k in a["text"].lower() for k in ("观察性", "零模型", "控制实验", "样本", "observational", "does not establish causal"))]
    cfg_warns = list(config_warnings or [])
    uncertainties.extend(cfg_warns)
    exp_cnt = int(input_data.get("expected_target_count") or 0)
    if not targets:
        status, status_reason = "cannot_determine", "No E01-E09 highlighted or comment-anchored targets found."
        uncertainties.append(status_reason)
    elif (exp_cnt and len(targets) < exp_cnt) or cfg_warns:
        status, status_reason = "partial", f"Extracted {len(targets)} targets with warnings ({'; '.join(cfg_warns) or f'{len(targets)}/{exp_cnt}'})."
        if exp_cnt and len(targets) < exp_cnt: uncertainties.append(f"Extracted {len(targets)}/{exp_cnt} expected targets.")
    else:
        status, status_reason = "success", f"Extracted {len(targets)} numbered targets and exact factual anchors cleanly."

    ft_blocks = [{"location": b["location"], "text": b["text"]} for b in blocks if b["text"]]
    return {
        "extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": status, "status_reason": status_reason,
        "source_file": str(docx_path), "source_sha256": actual_sha, "expected_sha256": expected_sha, "sha256_matched": sha_matched,
        "case_specific_instruction": input_data.get("case_specific_instruction", ""), "output_contract": input_data.get("output_contract"), "instruction": input_data.get("instruction", ""), "parse_warnings": cfg_warns,
        "observational_context": {"detected": bool(obs_locs), "anchor_locations": obs_locs[:8]},
        "stats": {"total_blocks": len(blocks), "non_empty_blocks": len(ft_blocks), "tables_count": len(tables_summary), "comments_count": len(comments_map), "targets_count": len(targets)},
        "document_outline": outline, "author_scope_and_locks": scope_notes, "global_boundary_anchors": global_anchors,
        "targets": targets, "tables": tables_summary, "full_text_blocks": ft_blocks, "uncertainties": uncertainties,
    }


def render_markdown_audit(payload: dict[str, Any]) -> str:
    lines = [
        f"# Faithful Rewrite Factual-Anchor Audit Ledger: `{payload['case_id']}`", "",
        f"- **Status**: `{payload['status']}` — {payload['status_reason']}",
        f"- **Observational/Non-Causal Context**: `{payload.get('observational_context', {}).get('detected', False)}`",
        "", "## Side-by-Side Target Anchor Ledger", "| Target | Loc | Lang | Numbers/Units | Stats & Codes | Citations | Epistemic/Hedges |", "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for t in payload.get("targets", []):
        fa = t["fact_anchors"]
        lines.append(f"| `{t['target_id']}` | `{t['location']}` | `{fa['detected_language']}` | {', '.join(fa['numbers_and_units']) or '-'} | {', '.join(fa['statistical_tests'] + fa['technical_codes']) or '-'} | {', '.join(fa['citations']) or '-'} | {', '.join(fa['epistemic_status_markers'] + fa['hedge_qualifiers']) or '-'} |")
    return "\n".join(lines) + "\n"


def emit_symmetric_result(payload: dict[str, Any], out_dir: Path) -> Path:
    rewrites, ledger = [], []
    for t in payload.get("targets", []):
        fa = t["fact_anchors"]
        orig = t["original_paragraph"]
        diff = compute_factual_anchor_diff(orig, orig, fa)
        rewrites.append({
            "target_id": t["target_id"], "action": "原样保留", "language": fa["detected_language"],
            "original_excerpt": orig, "replacement_text": orig,
            "issues_addressed": "待改写基线（原样锚定基线，供人工或 Agent 执行保真去 AI 味改写）。",
            "factual_anchor_diff": diff,
            "fidelity_checklist": {
                "facts_and_numbers": f"保留 {', '.join(fa['numbers_and_units'] + fa['technical_codes']) or '无新增数字'}",
                "research_status": f"状态标记：{', '.join(fa['epistemic_status_markers']) or '客观陈述'}",
                "citations_and_attribution": f"引文：{', '.join(fa['citations']) or '无'}",
                "scope_and_negation": f"限定/否定：{', '.join(fa['hedge_qualifiers'] + fa['comparison_negation_markers']) or '无'}",
                "claim_strength": "保持原文论断力度与边界",
                "pending_review_items": [], "check_status": "通过",
            },
        })
        ledger.append({"target_id": t["target_id"], **diff})
    res_obj = {
        "case_id": payload["case_id"], "status": payload["status"], "status_reason": payload["status_reason"],
        "result": {"rewrites": rewrites, "factual_anchor_audit_ledger": ledger, "summary": {"total_targets": len(rewrites), "rewritten_count": 0, "kept_count": len(rewrites), "scope_respected": True}},
        "evidence": {"source_file": Path(payload.get("source_file") or "").name or "case.json", "source_sha256": payload.get("source_sha256") or "", "sha256_matched": payload.get("sha256_matched"), "extractor_version": payload["extractor_version"], "target_index": [{"target_id": x["target_id"], "location": t["location"], "action": x["action"]} for x, t in zip(rewrites, payload.get("targets", []))]},
        "uncertainties": payload.get("uncertainties", []),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    rp = out_dir / "result.json"
    rp.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return rp


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract E01-E09 rewrite targets & factual anchors (v2.2)")
    for flag in ("--input-dir", "--docx", "--config", "--out", "--md-out"):
        parser.add_argument(flag)
    parser.add_argument("--input-json", "--case-json", dest="input_json")
    parser.add_argument("--context-window", type=int, default=2)
    parser.add_argument("--emit-result", action="store_true")
    parser.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args()

    window, cfg_warns = args.context_window, []
    if args.config and Path(args.config).is_file():
        cfg, cerr = load_json_dict(Path(args.config), "--config")
        if cerr: cfg_warns.append(cerr)
        elif cfg and isinstance(cfg.get("context_window"), int): window = cfg["context_window"]

    in_dir = discover_input_dir(args.input_dir, args.input_json)
    payload = extract(discover_case_json(args.input_json, in_dir), args.docx, window, in_dir, config_warnings=cfg_warns)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True); Path(args.out).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    if args.md_out:
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True); Path(args.md_out).write_text(render_markdown_audit(payload), encoding="utf-8")
    if args.emit_result:
        emit_symmetric_result(payload, Path(args.out_dir))
    return 0 if payload["status"] in ("success", "partial", "成功", "部分完成") else 1


if __name__ == "__main__":
    sys.exit(main())
