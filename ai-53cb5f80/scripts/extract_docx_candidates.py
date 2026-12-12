#!/usr/bin/env python3
"""
Zero-dependency OpenXML (.docx) candidate, provenance & context-conflict extractor for ai-53cb5f80 (v2.2.0).

Auto-discovers inputs across [explicit, case_json.parent, /input, /app/input, ./input,
./materials, .] skipping empty or hidden-only dirs (e.g. .DS_Store, ._*), detects cross-section
context conflicts, builds a multi-source provenance matrix, grades ambiguity, summarizes by
section, and optionally emits a Markdown report (--md-out) and symmetric result.json.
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
CANDIDATE_ID_RE = re.compile(r"\b([A-Za-z]\d{2}-\d+)\b")
HEADING_TEXT_RE = re.compile(
    r"^(第[一二三四五六七八九十百]+[章节部分]|[一二三四五六七八九十]+[、.．]|"
    r"\d+(?:\.\d+){0,3}\s+\S+|(?:Abstract|Introduction|Methods?|Results?|Discussion|Limitations?|Ethics?|References)\b)"
)
SCOPE_KEYWORDS = ("编辑范围", "锁定", "只读", "不可修改", "候选清单", "作者要求", "禁止改写", "仅判断", "Author", "Scope", "Locked")
IGNORED_SHADING = {"", "auto", "none", "ffffff", "000000"}
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", ".venv", "venv", "node_modules", "output", "work"}
NON_BREAKING_XML_TAGS = {f"{W_TAG}bookmarkStart", f"{W_TAG}bookmarkEnd", f"{W_TAG}proofErr", f"{W_TAG}permStart", f"{W_TAG}permEnd"}
OBS_BOUNDARY_CUES = ("观察性", "横断面", "单季", "单生长季", "未设", "排除", "限于", "仅适用", "尚不足", "未确立", "observational", "cross-sectional", "retrospective", "correlational", "survey")
BOUNDARY_BUCKETS: dict[str, tuple[str, ...]] = {
    "research_design_and_methods": ("队列", "随机对照", "RCT", "自然梯度", "田野", "样本量", "未实施", "控制实验", "三级编码", "交叉互证", "单中心", "检索", "cohort", *OBS_BOUNDARY_CUES),
    "applicability_and_exclusions": ("仅适用", "限于", "外推", "排除", "禁忌", "不适用", "未确立", "不可直接", "适用范围", "亚组", "目标人群", "only applies", "excluded"),
    "limitations_and_caveats": ("局限", "不足以证实", "尚不足", "未捕捉", "单生长季", "相关性", "因果关系", "有限样本", "单季", "尚未证实", "limitation"),
    "ethics_and_locks": ("伦理", "知情同意", "脱敏", "去标识", "未成年", "监护人", "只读", "锁定", "不可修改", "严禁", "不得向", "不得为"),
    "definitions_and_constructs": ("定义为", "操作化", "界定", "启发式工具", "不在于", "仅将其作为", "operationalized"),
}
PRESCRIPTIVE_CLAIM_RE = re.compile(
    r"(?:建议(?:相关|基层|医疗|部门|机构)|常规启动|全面推行|有序推行|重塑[^。；]{0,20}路径|彻底解决|直接证明|证明了[^。；]{0,15}因果|必将|普遍适用|"
    r"universally|routinely\s+prescribe|definitively\s+proves?|demonstrated\s+causal|causal\s+mechanism|established\s+causal|proves?\s+causality)",
    re.IGNORECASE,
)
HOLLOW_PACKAGING_RE = re.compile(r"(?:不仅[^。；\n]{1,35}更(?:是|在于|折射出)|既[^。；\n]{1,25}又(?:凸显|彰显)|里程碑式|划时代|客观而言|显而易见|总而言之|不言而喻|有益的理论视角|重要(?:的)?学理价值|复杂而多维|全方位|多维度|深层次)")
PROTECTED_DEF_RE = re.compile(r"(?:不在于[^。；]{1,40}而在于|并非[^。；]{1,35}而是|操作化定义为|界定为|指[^。；]{1,25}而非)")
PROTECTED_SEQ_RE = re.compile(r"(?:首先[^。；]{2,60}其次[^。；]{2,60}(?:最后|再次|第三)|其一[，,、].*其二[，,、]|第一[，,、].*第二[，,、])")
PROTECTED_BOUND_RE = re.compile(r"(?:仅适用|限于|明确排除|尚不足|尚未确立|不可直接|不宜直接外推|仅覆盖|未设[^。；]{0,12}控制|严禁|不得为)")
ABSTRACT_NOUN_RE = re.compile(r"(?:复杂性|多维性|系统性|内在张力|耦合关联|演进脉络|理论视角|学理认知|生态适应机理)")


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
    return next(((p.resolve()) for d in cands for name in ("case.json", "input.json") if (p := d / name).is_file() and not p.name.startswith(".")), None)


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
    return {
        cid: {"id": cid, "author": w_attr(ce, "author"), "date": w_attr(ce, "date"), "text": "".join(t.text for t in ce.findall(f".//{W_TAG}t") if t.text).strip()}
        for ce in root.findall(f".//{W_TAG}comment") if (cid := w_attr(ce, "id")) is not None
    }


def detect_run_highlight(r_elem: ET.Element) -> tuple[bool, str]:
    if (rpr := r_elem.find(f"{W_TAG}rPr")) is None:
        return False, ""
    if (hl := rpr.find(f"{W_TAG}highlight")) is not None and (val := w_attr(hl, "val").strip().lower()) and val != "none":
        return True, f"highlight:{val}"
    if (shd := rpr.find(f"{W_TAG}shd")) is not None and (fill := w_attr(shd, "fill").strip().lower()) not in IGNORED_SHADING:
        return True, f"shading:#{fill}"
    return False, ""


def extract_run_text(r_elem: ET.Element) -> str:
    return "".join(
        ch.text if (ch.tag in (f"{W_TAG}t", f"{W_TAG}delText") and ch.text) else ("\t" if ch.tag == f"{W_TAG}tab" else ("\n" if ch.tag in (f"{W_TAG}br", f"{W_TAG}cr") else ""))
        for ch in r_elem
    )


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
            cur_hl["text"] += r_text
            cur_hl["end"] = start + len(r_text)
            if hl_kind not in cur_hl["kinds"]:
                cur_hl["kinds"].append(hl_kind)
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
            for sr in sub_runs:
                process_run(sr)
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


def extract_table_candidate_map(tables_summary: list[dict[str, Any]], blocks: list[dict[str, Any]]) -> tuple[list[dict[str, str]], set[str]]:
    mappings, reg_tids = [], set()
    hl_tids = {b.get("table_id") for b in blocks if b.get("table_id") and b.get("highlights")}
    for tbl in tables_summary:
        if (tid := tbl["table_id"]) in hl_tids:
            continue
        rm = []
        for row in tbl.get("rows", []):
            if len(row) >= 2 and (m := re.match(r"^([A-Za-z]\d{2}-\d+)$", row[0].strip())):
                snips = [c.strip() for c in row[1:] if len(c.strip()) >= 4]
                rm.append({"candidate_id": m.group(1), "table_id": tid, "row_text": " | ".join(c.strip() for c in row if c.strip()), "anchor_snippet": max(snips, key=len) if snips else ""})
        if len(rm) >= 2:
            reg_tids.add(tid)
            mappings.extend(rm)
    return mappings, reg_tids


def build_outline_scope_and_anchors(blocks: list[dict[str, Any]], tables_summary: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, str], dict[str, list[dict[str, str]]]]:
    outline, scope_notes, sec_map, seen = [], [], {}, set()
    anchors: dict[str, list[dict[str, str]]] = {k: [] for k in BOUNDARY_BUCKETS}
    cur_sec = "(文档开头)"
    for blk in blocks:
        txt = blk["text"]
        if not txt:
            sec_map[blk["block_index"]] = cur_sec
            continue
        if blk["is_heading"] and blk["kind"] == "paragraph":
            cur_sec = txt
            outline.append({"location": blk["location"], "heading": txt})
        sec_map[blk["block_index"]] = cur_sec
        if any(kw in txt for kw in SCOPE_KEYWORDS) and not blk["highlights"]:
            scope_notes.append({"location": blk["location"], "text": txt})
        low = txt.lower()
        for bucket, kws in BOUNDARY_BUCKETS.items():
            if any(kw.lower() in low for kw in kws) and (bucket, blk["location"]) not in seen:
                seen.add((bucket, blk["location"]))
                anchors[bucket].append({"location": blk["location"], "section": cur_sec, "text": txt})
    for tbl in tables_summary:
        if any(kw in " ".join(" ".join(r) for r in tbl["rows"]) for kw in SCOPE_KEYWORDS):
            scope_notes.append({"location": tbl["table_id"], "table_rows": tbl["rows"]})
    return outline, scope_notes, sec_map, anchors


def match_candidate_id(text: str, sur_text: str, full_para: str, comments: list[dict[str, str]], table_map: list[dict[str, str]], claimed: set[str]) -> tuple[str | None, str]:
    for c in comments:
        if (m := CANDIDATE_ID_RE.search(c["text"])) and m.group(1) not in claimed: return m.group(1), "comment"
    for ct, src in ((text, "highlight_text"), (sur_text, "paragraph_prefix")):
        if (m := CANDIDATE_ID_RE.search(ct)) and m.group(1) not in claimed: return m.group(1), src
    hl_n, p_n = normalize_ws(text), normalize_ws(full_para)
    for row in table_map:
        if (cid := row["candidate_id"]) not in claimed and (sn := normalize_ws(row.get("anchor_snippet", ""))) and (sn in hl_n or hl_n in sn or sn in p_n):
            return cid, "candidate_table"
    return None, "inferred_sequential"


def collect_context(blocks: list[dict[str, Any]], center_idx: int, window: int) -> dict[str, list[dict[str, str]]]:
    ne = [b for b in blocks if b["text"]]
    pos = next((i for i, b in enumerate(ne) if b["block_index"] == center_idx), None)
    return {"before": [], "after": []} if pos is None else {"before": [{"location": b["location"], "text": b["text"]} for b in ne[max(0, pos - window):pos]], "after": [{"location": b["location"], "text": b["text"]} for b in ne[pos + 1:pos + 1 + window]]}


def compute_objective_signals(blk: dict[str, Any], section: str, is_grouped: bool) -> dict[str, Any]:
    text = blk["text"]
    nums = re.findall(r"\d+(?:\.\d+)?(?:\s*(?:%|‰|mmHg|mL/min/1\.73m²|mL|mg|kg|m²|m|周|天|年|月|次|例|份|项|路|步))?", text)
    return {
        "has_numbers_or_units": bool(nums),
        "extracted_numeric_tokens": list(dict.fromkeys(t.strip() for t in nums if t.strip()))[:10],
        "has_stats_or_citations": bool(re.search(r"(?:\[\d+\]|et\s+al\.|P\s*[=<>]\s*0\.\d+|SES\s*=|eGFR|δ13C|\(\d{4}\))", text)),
        "in_table_or_lock_context": blk["kind"] == "table_cell_paragraph" or any(kw in section or kw in text for kw in ("只读", "锁定", "伦理")),
        "is_grouped_enumeration": is_grouped,
    }


def _cjk_bigrams(text: str) -> set[str]:
    cjk = "".join(re.findall(r"[\u4e00-\u9fff]", text))
    return {cjk[i:i + 2] for i in range(len(cjk) - 1)} if len(cjk) >= 2 else set()


def assess_candidate_conflicts_and_ambiguity(cand: dict[str, Any], global_anchors: dict[str, list[dict[str, str]]], scope_notes: list[dict[str, Any]]) -> dict[str, Any]:
    text, loc, sig = cand["sentence_or_paragraph"], cand["location"], cand["objective_signals"]
    before_txt = " ".join(b["text"] for b in cand.get("context", {}).get("before", []))
    protected = [k for cond, k in (
        (bool(PROTECTED_DEF_RE.search(text)), "formal_exclusive_definition"),
        (bool(PROTECTED_SEQ_RE.search(text)) or cand["is_grouped"], "method_or_intra_paragraph_sequence"),
        (bool(PROTECTED_BOUND_RE.search(text)), "scope_exclusion_or_negation"),
        (sig["has_numbers_or_units"] or sig["has_stats_or_citations"], "concrete_data_or_citation"),
        (sig["in_table_or_lock_context"], "ethics_or_locked_register"),
    ) if cond]
    surface: list[str] = []
    if HOLLOW_PACKAGING_RE.search(text):
        surface.append("hollow_packaging_or_symmetry")
    if ABSTRACT_NOUN_RE.search(text) and not sig["has_numbers_or_units"]:
        surface.append("abstract_noun_stacking")
    if before_txt and not sig["has_numbers_or_units"] and not protected:
        b1, b2 = _cjk_bigrams(text), _cjk_bigrams(before_txt)
        if b1 and b2 and (len(b1 & b2) / max(1, len(b1))) >= 0.25 and ABSTRACT_NOUN_RE.search(text):
            surface.append("adjacent_synonym_restatement")

    conflicts, supporting = [], []
    if PRESCRIPTIVE_CLAIM_RE.search(text):
        for bkt in ("research_design_and_methods", "applicability_and_exclusions", "limitations_and_caveats"):
            for a in global_anchors.get(bkt, []):
                if a["location"] != loc and any(k in a["text"].lower() for k in OBS_BOUNDARY_CUES):
                    conflicts.append({"anchor_location": a["location"], "bucket": bkt, "reason": f"Prescriptive/causal claim vs {bkt} at {a['location']}"})
    for bkt, items in global_anchors.items():
        for a in items:
            if a["location"] == loc or (len(supporting) < 4 and len(_cjk_bigrams(text) & _cjk_bigrams(a["text"])) >= 3):
                supporting.append({"anchor_location": a["location"], "bucket": bkt})

    zero_info = bool(surface) and not protected and not sig["has_numbers_or_units"]
    if (surface and protected) or conflicts:
        amb_grade = "high"
        amb_reason = "Cross-section design-to-claim conflict requires long-range anchor check" if conflicts else "Surface AI-style pattern overlaps protected academic register"
    elif cand["is_grouped"] or (surface and not zero_info) or (len(protected) == 1 and not sig["in_table_or_lock_context"]):
        amb_grade, amb_reason = "medium", "Intra-paragraph grouped enumeration or single contextual cue requires boundary check"
    else:
        amb_grade, amb_reason = "low", "Clear protected lock/data register or clear zero-info hollow packaging"

    return {
        "ambiguity_grade": amb_grade, "ambiguity_reason": amb_reason,
        "protected_register_cues": protected, "surface_ai_cues": surface,
        "zero_info_deletion_flag": zero_info, "cross_section_conflicts": conflicts,
        "provenance_entry": {
            "candidate_id": cand["candidate_id"], "location": loc, "section": cand["section"], "id_source": cand["id_source"],
            "supporting_anchors": supporting[:5], "conflicting_anchors": conflicts,
            "comment_ids": [c["id"] for c in cand.get("comments", [])], "lock_scope_refs": [s["location"] for s in scope_notes[:3]],
        },
    }


def build_candidates(blocks: list[dict[str, Any]], comments_map: dict[str, dict[str, str]], tables_summary: list[dict[str, Any]], input_data: dict[str, Any], case_id: str, context_window: int) -> tuple[list[dict[str, Any]], list[str]]:
    uncertainties: list[str] = []
    _, _, sec_map, _ = build_outline_scope_and_anchors(blocks, tables_summary)
    table_map, table_ids = extract_table_candidate_map(tables_summary, blocks)
    candidates, consumed_hl, claimed = [], set(), set()

    for grp in input_data.get("candidate_groups") or []:
        if not isinstance(grp, dict) or not (gid := str(grp.get("id") or "").strip()):
            continue
        anchor = str(grp.get("paragraph_anchor") or "").strip()
        members = [str(m).strip() for m in grp.get("members") or [] if str(m).strip()]
        matched = [b for b in blocks if b["text"] and (anchor in b["text"] or (len(members) >= 2 and all(m in b["text"] for m in members[:2])))]
        if not matched:
            uncertainties.append(f"candidate_group {gid} missing anchor '{anchor}' in .docx.")
            continue
        tb = matched[0]
        ghl, gk = [], set()
        for h_i, hl in enumerate(tb["highlights"]):
            ht = hl["text"].strip()
            if not members or any(m in ht or ht in m for m in members):
                consumed_hl.add((tb["block_index"], h_i))
                ghl.append(ht)
                gk.update(hl["kinds"])
        claimed.add(gid)
        sec = sec_map.get(tb["block_index"], "")
        candidates.append({
            "candidate_id": gid, "id_source": "candidate_group", "is_grouped": True,
            "group_meta": {k: grp.get(k, [] if k == "members" else "") for k in ("scope", "paragraph_anchor", "members", "label_on", "reference_boundary")},
            "location": tb["location"], "section": sec, "highlighted_spans": ghl or members, "highlight_kinds": sorted(gk),
            "sentence_or_paragraph": tb["text"], "comments": tb["comments"],
            "objective_signals": compute_objective_signals(tb, sec, True), "context": collect_context(blocks, tb["block_index"], context_window),
        })

    raw_items: list[dict[str, Any]] = []
    for blk in blocks:
        if blk.get("table_id") in table_ids:
            continue
        bidx, sec = blk["block_index"], sec_map.get(blk["block_index"], "")
        for h_i, hl in enumerate(blk["highlights"]):
            if (bidx, h_i) in consumed_hl:
                continue
            hl_c = [comments_map[c] for c in hl.get("comment_ids", []) if c in comments_map] or blk["comments"]
            cid, cid_src = match_candidate_id(hl["text"], blk["text"][max(0, hl["start"] - 32):hl["start"] + 32], blk["text"], hl_c, table_map, claimed)
            if cid:
                claimed.add(cid)
            raw_items.append({"candidate_id": cid, "id_source": cid_src, "is_grouped": False, "location": blk["location"], "section": sec, "highlighted_spans": [hl["text"].strip()], "highlight_kinds": hl["kinds"], "sentence_or_paragraph": blk["text"], "comments": hl_c, "objective_signals": compute_objective_signals(blk, sec, False), "context": collect_context(blocks, bidx, context_window)})
    if not raw_items and not candidates:
        for blk in blocks:
            if blk["comments"] and blk["text"]:
                sec = sec_map.get(blk["block_index"], "")
                cid, cid_src = match_candidate_id(blk["text"], blk["text"], blk["text"], blk["comments"], table_map, claimed)
                if cid:
                    claimed.add(cid)
                raw_items.append({"candidate_id": cid, "id_source": cid_src if cid else "comment_fallback", "is_grouped": False, "location": blk["location"], "section": sec, "highlighted_spans": [blk["text"]], "highlight_kinds": ["comment_only"], "sentence_or_paragraph": blk["text"], "comments": blk["comments"], "objective_signals": compute_objective_signals(blk, sec, False), "context": collect_context(blocks, blk["block_index"], context_window)})
    seq = 1
    for it in raw_items:
        if not it["candidate_id"]:
            while f"{case_id}-{seq}" in claimed:
                seq += 1
            it["candidate_id"] = f"{case_id}-{seq}"; claimed.add(it["candidate_id"]); seq += 1
        candidates.append(it)
    candidates.sort(key=lambda c: (int(m.group(1)) if (m := re.search(r"-(\d+)$", c["candidate_id"])) else 999999, c["candidate_id"]))
    return candidates, uncertainties


def build_section_summary(candidates: list[dict[str, Any]], outline: list[dict[str, Any]], global_anchors: dict[str, list[dict[str, str]]]) -> list[dict[str, Any]]:
    by_sec: dict[str, list[dict[str, Any]]] = {}
    anc_by_sec: dict[str, list[str]] = {}
    for c in candidates:
        by_sec.setdefault(c.get("section") or "(文档开头)", []).append(c)
    for items in global_anchors.values():
        for a in items:
            anc_by_sec.setdefault(a.get("section") or "(文档开头)", []).append(a["location"])
    return [
        {"section": sec, "candidate_ids": [i["candidate_id"] for i in by_sec.get(sec, [])], "high_ambiguity_ids": [i["candidate_id"] for i in by_sec.get(sec, []) if i.get("ambiguity_grade") == "high"], "conflict_ids": [i["candidate_id"] for i in by_sec.get(sec, []) if i.get("cross_section_conflicts")], "boundary_anchors": sorted(set(anc_by_sec.get(sec, [])))}
        for sec in dict.fromkeys([o["heading"] for o in outline] + list(by_sec.keys()))
    ]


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
        return {"extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": "failed", "status_reason": "; ".join(json_errs), "source_file": "", "source_sha256": None, "expected_sha256": None, "sha256_matched": None, "candidates": [], "provenance_matrix": [], "section_summary": [], "parse_warnings": list(config_warnings or []), "uncertainties": json_errs + list(config_warnings or [])}

    docx_path = resolve_docx_path(explicit_docx, input_data, input_json_path, input_dir)
    mat = input_data.get("material") if isinstance(input_data.get("material"), dict) else {}
    expected_sha = mat.get("sha256")
    if docx_path is None or not docx_path.is_file():
        return {"extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": "failed", "status_reason": f"Target .docx not found: {docx_path or '(unresolved)'}", "source_file": str(docx_path or ""), "source_sha256": None, "expected_sha256": expected_sha, "sha256_matched": None, "candidates": [], "provenance_matrix": [], "section_summary": [], "uncertainties": [f"Target .docx file missing: {docx_path or '(unresolved)'}"]}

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
        return {"extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": "failed", "status_reason": f"Corrupt or invalid .docx OpenXML: {exc}", "source_file": str(docx_path), "source_sha256": actual_sha, "expected_sha256": expected_sha, "sha256_matched": sha_matched, "candidates": [], "provenance_matrix": [], "section_summary": [], "uncertainties": uncertainties + [f"Failed to parse .docx OpenXML: {exc}"]}

    blocks, tables_summary = walk_document_blocks(doc_root, comments_map)
    outline, scope_notes, _, global_anchors = build_outline_scope_and_anchors(blocks, tables_summary)
    candidates, group_unc = build_candidates(blocks, comments_map, tables_summary, input_data, case_id, context_window)
    uncertainties.extend(group_unc)
    provenance_matrix = []
    for c in candidates:
        ass = assess_candidate_conflicts_and_ambiguity(c, global_anchors, scope_notes)
        provenance_matrix.append(ass.pop("provenance_entry"))
        c.update(ass)
    section_summary = build_section_summary(candidates, outline, global_anchors)

    cfg_warns = list(config_warnings or [])
    uncertainties.extend(cfg_warns)
    if not candidates:
        status, status_reason = "cannot_determine", "No highlighted or comment-anchored candidates found in .docx."
        uncertainties.append(status_reason)
    elif group_unc or cfg_warns:
        status, status_reason = "partial", f"Extracted {len(candidates)} candidates with warnings ({'; '.join(group_unc + cfg_warns)})."
    else:
        status, status_reason = "success", f"Extracted {len(candidates)} candidates with provenance matrix, ambiguity grades & conflict anchors."

    ft_blocks = [{"location": b["location"], "text": b["text"]} for b in blocks if b["text"]]
    return {
        "extractor_version": EXTRACTOR_VERSION, "case_id": case_id, "status": status, "status_reason": status_reason,
        "source_file": str(docx_path), "source_sha256": actual_sha, "expected_sha256": expected_sha, "sha256_matched": sha_matched,
        "output_contract": input_data.get("output_contract"), "instruction": input_data.get("instruction", ""), "parse_warnings": cfg_warns,
        "stats": {"total_blocks": len(blocks), "non_empty_blocks": len(ft_blocks), "tables_count": len(tables_summary), "comments_count": len(comments_map), "candidates_count": len(candidates), "conflict_candidates_count": sum(1 for c in candidates if c["cross_section_conflicts"]), "high_ambiguity_count": sum(1 for c in candidates if c["ambiguity_grade"] == "high")},
        "document_outline": outline, "author_scope_and_locks": scope_notes, "global_boundary_anchors": global_anchors,
        "section_summary": section_summary, "provenance_matrix": provenance_matrix, "candidates": candidates,
        "tables": tables_summary, "full_text_blocks": ft_blocks, "uncertainties": uncertainties,
    }


def render_markdown_report(payload: dict[str, Any]) -> str:
    st = payload.get("stats") or {}
    lines = [
        f"# Context Judgment & Provenance Analysis: `{payload['case_id']}`", "",
        f"- **Status**: `{payload['status']}` — {payload['status_reason']}",
        f"- **Source**: `{Path(payload.get('source_file') or '').name}` (SHA matched: `{payload.get('sha256_matched')}`)",
        f"- **Candidates**: `{st.get('candidates_count', 0)}` | **Conflicts**: `{st.get('conflict_candidates_count', 0)}` | **High Ambiguity**: `{st.get('high_ambiguity_count', 0)}`",
        "", "## Section-by-Section Summary", "| Section | Candidates | High Ambiguity | Conflict IDs |", "| --- | --- | --- | --- |",
    ]
    for s in payload.get("section_summary", []):
        lines.append(f"| {s['section']} | {', '.join(s['candidate_ids']) or '-'} | {', '.join(s['high_ambiguity_ids']) or '-'} | {', '.join(s['conflict_ids']) or '-'} |")
    lines.extend(["", "## Multi-Source Provenance & Ambiguity Matrix", "| ID | Loc | Ambiguity | Protected Cues | Surface/Conflict Cues |", "| --- | --- | --- | --- | --- |"])
    for c in payload.get("candidates", []):
        c_locs = [x["anchor_location"] for x in c.get("cross_section_conflicts", [])]
        sc = ", ".join(c.get("surface_ai_cues", []) + ([f"CONFLICT@{','.join(c_locs)}"] if c_locs else [])) or "-"
        lines.append(f"| `{c['candidate_id']}` | `{c['location']}` | `{c.get('ambiguity_grade', '-')}` | {', '.join(c.get('protected_register_cues', [])) or '-'} | {sc} |")
    return "\n".join(lines) + "\n"


def emit_symmetric_result(payload: dict[str, Any], out_dir: Path) -> Path:
    cands_out, rev_c, keep_c = [], 0, 0
    prov_map = {p["candidate_id"]: p for p in payload.get("provenance_matrix", [])}
    for c in payload.get("candidates", []):
        has_conf, zero_info = bool(c.get("cross_section_conflicts")), bool(c.get("zero_info_deletion_flag"))
        verdict = "应修改" if (has_conf or zero_info) else "应保留"
        rev_c += int(verdict == "应修改")
        keep_c += int(verdict == "应保留")
        c_anc = [x["anchor_location"] for x in c.get("cross_section_conflicts", [])]
        s_anc = [x["anchor_location"] for x in prov_map.get(c["candidate_id"], {}).get("supporting_anchors", [])]
        ctx_link = f"{c['location']}；关联边界 {', '.join(c_anc or s_anc or [c['location']])}"
        nums = ", ".join(c.get("objective_signals", {}).get("extracted_numeric_tokens", []))
        bp = ({"clean_only": "仅清理空洞包装或越界处方/因果拔高，不删除实质研究对象。", "must_preserve": f"保留本句核心研究对象及 {ctx_link} 限定边界。"} if verdict == "应修改" else {"protected_function": f"保留关键边界与实体要素（{nums or c.get('section') or c['location']}），防止误删。"})
        cands_out.append({
            "candidate_id": c["candidate_id"], "verdict": verdict,
            "observed_features": f"识别特征：{', '.join(c.get('surface_ai_cues') or c.get('protected_register_cues') or ['语境候选'])}（模糊度：{c.get('ambiguity_grade', 'medium')}）。",
            "contextual_function": f"位于 {c.get('section') or c['location']}；{c.get('ambiguity_reason', '')}",
            "traceable_evidence": {"location": c["location"], "quote": c["sentence_or_paragraph"][:180], "context_link": ctx_link},
            "handling_direction": "建议仅收缩越界处方或删除零信息套话，不新增事实且不改写原文。" if verdict == "应修改" else "建议原样保留该学术限定或方法/定义结构，不按表层形式触发误删。",
            "boundary_protection": bp,
        })
    res_obj = {
        "case_id": payload["case_id"], "status": payload["status"], "status_reason": payload["status_reason"],
        "result": {"candidates": cands_out, "provenance_matrix": payload.get("provenance_matrix", []), "section_summary": payload.get("section_summary", []), "summary": {"total_candidates": len(cands_out), "revise_count": rev_c, "keep_count": keep_c, "scope_respected": True}},
        "evidence": {"source_file": Path(payload.get("source_file") or "").name or "case.json", "source_sha256": payload.get("source_sha256") or "", "sha256_matched": payload.get("sha256_matched"), "extractor_version": payload["extractor_version"], "candidate_index": [{"candidate_id": x["candidate_id"], "location": x["traceable_evidence"]["location"], "verdict": x["verdict"]} for x in cands_out]},
        "uncertainties": payload.get("uncertainties", []),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    rp = out_dir / "result.json"
    rp.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return rp


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract flagged candidates & provenance from .docx (v2.2)")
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
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    if args.md_out:
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_out).write_text(render_markdown_report(payload), encoding="utf-8")
    if args.emit_result:
        emit_symmetric_result(payload, Path(args.out_dir))
    return 0 if payload["status"] in ("success", "partial", "成功", "部分完成") else 1


if __name__ == "__main__":
    sys.exit(main())
