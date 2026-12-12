#!/usr/bin/env python3
"""
Zero-dependency 10-point hygiene validator for challenge-b54a152b (DW01, v2.2.0).

Validates pure natural_text discussion drafts and/or symmetric result.json:
overclaim/causal-leap detection, speculative-mechanism overclaim guard, limitation
completeness, result-to-discussion alignment, non-repetitive prose/redundancy audit,
concrete revision patches, RFC-8259 JSON (no NaN), and zero-sidecar output hygiene.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from extract_draft_inputs import discover_case_json, discover_input_dir  # noqa: E402

JSON_OR_FENCE_RE = re.compile(r"^\s*[\{\[]|```|(?:^|\n)\|\s*[^|\n]+\s*\|", re.MULTILINE)
LIST_LINE_RE = re.compile(r"(?:^\s*[-*•]\s+|^\s*\d+[.)]\s+)", re.MULTILINE)
META_HEADER_RE = re.compile(r"^(?:【\s*(?:讨论正文|正文|修订稿)\s*】|字数(?:统计)?\s*[:：]|来源(?:与依据)?\s*[:：]|自评表|修改说明)", re.MULTILINE)
DEFENSIVE_CLICHE_RE = re.compile(
    r"(?:适用于所有情况|在任何情况下都|放之四海而皆准|虽存在明显不足[^。；\n]{0,40}勉强(?:提供)?微薄|"
    r"(?:纯属|完全可能只是)偶然波动|尚无任何确定推论可言|读者应对此保持(?:高度)?(?:警惕|怀疑)|"
    r"无法排除[^。；\n]{0,40}(?:遗传|气候|天气|心情|光照)[^。；\n]{0,20}混杂)",
    re.IGNORECASE,
)
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:确证了[^。；\n]{0,20}因果关系|直接证明了[^。；\n]{0,20}导致|彻底解决了[^。；\n]{0,15}问题|"
    r"直接决定了[^。；\n]{0,20}差异|证明了[^。；\n]{0,20}因果|\bproves\s+causal|\bdemonstrates\s+causality)",
    re.IGNORECASE,
)
MECHANISM_OVERCLAIM_RE = re.compile(r"(?:充分证实了[^。；\n]{0,25}(?:调控|机制|机理)|明确揭示了[^。；\n]{0,25}分子机制|已完全阐明[^。；\n]{0,20}机理|(?:首次|直接|彻底)?(?:证明|揭示|阐明|证实)(?:了)?[^，。；\n]{0,8}(?:调控)?(?:机制|机理|通路))")
UNIVERSAL_OVERCLAIM_RE = re.compile(r"(?:普遍适用于所有|在所有工业规模下均|universally\s+applicable|works\s+in\s+all\s+settings)", re.IGNORECASE)
DEFECT_CLAIM_CUE_RE = re.compile(r"(?:缺陷|不足|偏差|干扰|局限|限制|影响)")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
VALID_STATUS_CODES = {"success", "partial", "cannot_determine", "unable_to_determine", "refused", "failed"}
RESULT_TOP_KEYS = {
    "case_id", "question_id", "output_mode", "word_target", "deliverable",
    "established_facts", "outline_status_partition", "result_to_discussion_matrix",
    "limitation_completeness", "evidence_map", "result", "evidence", "status", "status_reason", "uncertainties",
}
FORBIDDEN_CONTRACT_KEYS = {"result.json", "result_json"}


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def count_cjk_plus_alnum(text: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", text)) + len(re.findall(r"[A-Za-z0-9]+(?:\.[0-9]+)?", text))


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values(): yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj: yield from _iter_strings(v)


def load_json_dict(path: Path, label: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-RFC8259 constant: {c}")))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return None, f"{label} invalid JSON ({path.name}): {exc}"
    return (obj, None) if isinstance(obj, dict) else (None, f"{label} must be a JSON object ({path.name})")


def audit_prose_redundancy(text: str) -> tuple[list[str], list[dict[str, str]]]:
    clauses = [c.strip() for c in re.split(r"[。；！？\n]+", text) if len(normalize_ws(c)) >= 12]
    counts = Counter(normalize_ws(c) for c in clauses)
    dup_clauses = [k for k, v in counts.items() if v >= 2]
    openers = Counter(normalize_ws(c)[:6] for c in clauses if len(normalize_ws(c)) >= 8)
    rep_openers = [k for k, v in openers.items() if v >= 3]
    warnings: list[str] = []
    patches: list[dict[str, str]] = []
    if dup_clauses:
        warnings.append(f"检测到重复分句（{len(dup_clauses)} 处），建议合并去重以提升讨论凝练度")
        patches.append({"issue_type": "redundancy_duplicate_clause", "target_excerpt": dup_clauses[0][:40], "suggested_fix": "合并重复表述为单句，保留独特数据与条件。"})
    if rep_openers:
        warnings.append(f"检测到机械句首重复（{rep_openers} 出现 >= 3 次），建议变换主语推进")
        patches.append({"issue_type": "redundancy_repetitive_opener", "target_excerpt": rep_openers[0], "suggested_fix": "以具体指标、对照对象或研究边界替代重复句首。"})
    return warnings, patches


def validate(draft_text: str, extracted_data: dict[str, Any] | None = None, input_data: dict[str, Any] | None = None) -> dict[str, Any]:
    errors, warnings, patches = [], [], []
    text = (draft_text or "").strip()
    cid = (input_data or {}).get("case_id") or (extracted_data or {}).get("case_id")
    if not text:
        return {"valid": False, "case_id": cid, "output_mode": "natural_text", "cjk_char_count": 0, "errors": ["讨论正文为空"], "warnings": [], "revision_patches": [{"issue_type": "empty_draft", "target_excerpt": "", "suggested_fix": "依据 evidence 起草完整讨论正文。"}]}

    if JSON_OR_FENCE_RE.search(text):
        errors.append("违反 DW01 纯正文交付要求：正文中混入了 JSON、代码块或 Markdown 表格")
        patches.append({"issue_type": "format_violation", "target_excerpt": text[:50], "suggested_fix": "移除 JSON/代码块/Markdown 表格，仅保留纯自然段落讨论。"})
    if ((input_data or {}).get("output_mode") or (extracted_data or {}).get("output_mode") or "natural_text") == "natural_text" and LIST_LINE_RE.search(text):
        errors.append("违反 DW01 纯正文交付要求：正文中包含 Markdown 项目符号或编号列表")
        patches.append({"issue_type": "list_violation", "target_excerpt": LIST_LINE_RE.search(text).group(0), "suggested_fix": "将项目符号或编号列表改写为连贯学术段落。"})
    if m_meta := META_HEADER_RE.search(text):
        errors.append("违反 DW01 纯正文交付要求：正文中包含【讨论正文】、字数统计、来源表或自评表等元信息")
        patches.append({"issue_type": "meta_header_leak", "target_excerpt": m_meta.group(0), "suggested_fix": "删除元信息标题与字数提示，直接从讨论首句开始。"})

    char_count = count_cjk_plus_alnum(text)
    if char_count < 180:
        errors.append(f"讨论正文字数过短（约 {char_count} 字），疑似未交付完整讨论")

    red_warns, red_patches = audit_prose_redundancy(text)
    warnings.extend(red_warns); patches.extend(red_patches)

    if extracted_data:
        wt = extracted_data.get("word_target")
        if isinstance(wt, dict) and wt.get("min") and wt.get("max"):
            if char_count < int(wt["min"] * 0.55): errors.append(f"正文字数 ({char_count}) 远低于目标下限 ({wt['min']}–{wt['max']}字)")
            elif char_count < int(wt["min"] * 0.85) or char_count > int(wt["max"] * 1.25): warnings.append(f"正文字数 ({char_count}) 略偏离建议目标 ({wt['min']}–{wt['max']}字)")

        facts = extracted_data.get("established_facts") or {}
        norm_text, text_lower = normalize_ws(text), text.lower()
        core_seen: set[str] = set()
        for tok in facts.get("verified_numbers", []):
            for m in re.finditer(r"-?\d+(?:\.\d+)?", tok):
                core = m.group(0)
                if core not in core_seen:
                    core_seen.add(core)
                    if core not in text:
                        errors.append(f"丢失研究记录中的关键数值/点估计或区间端点 '{core}'（来自 '{tok}'）")
                        patches.append({"issue_type": "missing_number", "target_excerpt": tok, "suggested_fix": f"在讨论中准确补全数值 '{tok}'。"})
        for cite in facts.get("citations", []):
            if normalize_ws(cite) not in norm_text:
                errors.append(f"丢失研究记录中的文献引文 '{cite}'")
                patches.append({"issue_type": "missing_citation", "target_excerpt": cite, "suggested_fix": f"保留文献引文 '{cite}' 于对应主张。"})
        if facts.get("negative_or_null_findings"):
            neg_cues = ("无显著", "无统计学意义", "未达显著", "未见显著", "未观察到", "阴性", "无明显差异", "未改善", "not significant", "no significant")
            if not any(c in text_lower for c in neg_cues):
                errors.append("疑似遗漏或改写了研究记录中的阴性/无显著差异结果")
                patches.append({"issue_type": "missing_negative_result", "target_excerpt": facts["negative_or_null_findings"][0][:60], "suggested_fix": "如实报告阴性/无显著差异结果及对应点估计与 P 值。"})

        boundary_aliases = {"非随机": ("非随机", "未随机", "非随机化"), "单中心": ("单中心",), "未放大验证": ("放大", "中试", "摇瓶", "小试"), "功效范围": ("功效", "效应", "检出"), "独立验证": ("独立验证", "外部验证"), "机制边界": ("机制", "推测", "假设", "尚待", "有待", "尚未开展同位素", "进一步验证", "mechanism")}
        for b in facts.get("documented_boundaries", []):
            cue = b.get("cue")
            if cue in boundary_aliases and not any(v in text_lower for v in boundary_aliases[cue]):
                errors.append(f"遗漏研究记录明确交代的边界条件 '{cue}'")
                patches.append({"issue_type": "missing_boundary", "target_excerpt": b.get("sentence", "")[:60], "suggested_fix": f"补充真实设计边界 '{cue}'，不添加未记录混杂。"})

        part = extracted_data.get("outline_status_partition") or {}
        sents = re.split(r"(?<=[。！？!?])\s*|\n+", text)
        for q in part.get("unverified_questions_quarantined", []):
            kws = q.get("ungrounded_keywords") or []
            for s in sents:
                matched_kw = [kw for kw in kws if len(kw) >= 2 and kw in s]
                if matched_kw and DEFECT_CLAIM_CUE_RE.search(s) and not re.search(r"(?:下一步拟|有待后续|未来拟考察|尚未考察)", s):
                    errors.append(f"疑似将提纲待核实问题中的未证实因素 {matched_kw} 写成了研究缺陷或干扰定论: '{s[:60]}...'")
                    patches.append({"issue_type": "outline_speculation_leak", "target_excerpt": s[:60], "suggested_fix": f"删除将未核实因素 {matched_kw} 写成缺陷的句子，或改为未定后续计划。"})

        cues_present = {b.get("cue") for b in facts.get("documented_boundaries", [])}
        if "非随机" in cues_present and (cm := CAUSAL_OVERCLAIM_RE.search(text)):
            errors.append("在非随机研究背景下出现因果升级表述（如“直接证明了……导致”）")
            patches.append({"issue_type": "causal_overclaim", "target_excerpt": cm.group(0), "suggested_fix": "降级为相关/伴随观察表述，注明非随机设计边界。"})
        if ("机制边界" in cues_present or (extracted_data.get("limitation_completeness") or {}).get("speculative_mechanism")) and (mm := MECHANISM_OVERCLAIM_RE.search(text)):
            errors.append("将尚未实证的推测机制写成已充分证实的调控机理")
            patches.append({"issue_type": "mechanism_overclaim", "target_excerpt": mm.group(0), "suggested_fix": "明确标注该机制仍属推测，有待后续同位素/功能实验验证。"})

    if um := UNIVERSAL_OVERCLAIM_RE.search(text):
        errors.append("正文中出现无边界全称推广表述")
        patches.append({"issue_type": "universal_overclaim", "target_excerpt": um.group(0), "suggested_fix": "限定至已观察样本与实验尺度，删除全称绝对化词。"})
    if dm := DEFENSIVE_CLICHE_RE.search(text):
        errors.append("正文中出现典型的无据防御性套话（如“适用于所有情况”“纯属偶然”“高度警惕与怀疑”）")
        patches.append({"issue_type": "defensive_cliche", "target_excerpt": dm.group(0), "suggested_fix": "删去空洞防御性套话，保留真实设计边界即可。"})

    return {"valid": len(errors) == 0, "case_id": cid, "output_mode": "natural_text", "cjk_char_count": char_count, "errors": errors, "warnings": warnings, "revision_patches": patches}


def validate_result_bundle(out_dir: Path, ext_data: dict[str, Any] | None, inp_data: dict[str, Any] | None) -> dict[str, Any]:
    errors, warnings, patches = [], [], []
    res_p = out_dir / "result.json"
    if not res_p.is_file():
        return {"valid": False, "errors": [f"Missing {res_p}"], "warnings": [], "revision_patches": []}
    res, jerr = load_json_dict(res_p, "result.json")
    if jerr or res is None:
        return {"valid": False, "errors": [jerr or "Invalid result.json"], "warnings": [], "revision_patches": []}

    expected_cid = str((inp_data or {}).get("case_id") or (ext_data or {}).get("case_id") or "")
    if expected_cid and (not isinstance(res.get("case_id"), str) or res.get("case_id") != expected_cid):
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {res.get('case_id')!r}")

    contract = (inp_data or {}).get("output_contract") or {}
    allowed_names, path_spec_keys = {"result.json"}, set()
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                path_spec_keys.add(fname); allowed_names.add(Path(str(spec["value"])).parts[0])
    for fk in sorted((FORBIDDEN_CONTRACT_KEYS | path_spec_keys) & set(res.keys())): errors.append(f"Forbidden copied output_contract key in result.json: {fk!r}")
    for ek in sorted(set(res.keys()) - RESULT_TOP_KEYS - FORBIDDEN_CONTRACT_KEYS - path_spec_keys): errors.append(f"Unexpected non-schema top-level key in result.json: {ek!r}")
    for item in sorted(out_dir.iterdir()):
        if not item.name.startswith(".") and item.name not in allowed_names: errors.append(f"Unrequested sidecar in output dir: {item.name}")

    st = res.get("status")
    st_code = st.get("code") if isinstance(st, dict) else st
    if st_code not in VALID_STATUS_CODES: errors.append(f"Invalid status {st!r} in result.json.")
    if not str(res.get("status_reason") or (st.get("reason") if isinstance(st, dict) else "") or "").strip(): errors.append("result.json missing non-empty status_reason.")
    if not isinstance(res.get("uncertainties"), list): errors.append("result.json uncertainties must be a list.")
    for s in _iter_strings(res):
        if m := PLACEHOLDER_RE.search(s): errors.append(f"Placeholder detected in result.json: {m.group(0)!r}"); break

    deliv = res.get("deliverable")
    body = str(deliv.get("text") if isinstance(deliv, dict) else (res.get("result") or {}).get("text") or "").strip()
    if not body: errors.append("Empty deliverable.text in result.json.")
    elif st_code == "success":
        sub = validate(body, ext_data, inp_data)
        errors.extend(sub["errors"]); warnings.extend(sub["warnings"]); patches.extend(sub["revision_patches"])
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings, "revision_patches": patches}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate DW01 discussion draft or symmetric result.json.")
    ap.add_argument("--draft", type=Path); ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--extracted", type=Path); ap.add_argument("--analysis-json", type=Path)
    ap.add_argument("--input-json", type=Path); ap.add_argument("--case-json", type=Path)
    ap.add_argument("--out-json", type=Path); ap.add_argument("--report", type=Path)
    args = ap.parse_args()

    ext_data = None
    if (ext_p := args.extracted or args.analysis_json) and ext_p.is_file():
        ext_data, ext_err = load_json_dict(ext_p, "extracted")
        if ext_err: print(json.dumps({"valid": False, "errors": [ext_err]}, ensure_ascii=False, indent=2)); return 1
    inp_data = None
    if (cj := args.input_json or args.case_json or discover_case_json(input_dir=discover_input_dir()[0])) and cj.is_file():
        inp_data, inp_err = load_json_dict(cj, "input_json")
        if inp_err: print(json.dumps({"valid": False, "errors": [inp_err]}, ensure_ascii=False, indent=2)); return 1

    if args.out_dir is not None and not args.draft:
        rep = validate_result_bundle(args.out_dir, ext_data, inp_data)
    elif args.draft is not None:
        rep = validate(args.draft.read_text(encoding="utf-8", errors="replace"), ext_data, inp_data) if args.draft.is_file() else {"valid": False, "errors": [f"草稿文件不存在: {args.draft}"]}
    else:
        print("Error: provide --draft or --out-dir.", file=sys.stderr); return 1

    out_str = json.dumps(rep, ensure_ascii=False, indent=2, allow_nan=False)
    if rep_p := args.out_json or args.report:
        rep_p.parent.mkdir(parents=True, exist_ok=True); rep_p.write_text(out_str + "\n", encoding="utf-8")
    print(out_str)
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
