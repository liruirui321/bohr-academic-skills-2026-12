#!/usr/bin/env python3
"""
Zero-dependency 8-point validator for challenge-b54a152b (DW01: Discussion Draft Hygiene, v2.0.0).
Validates pure natural_text discussion drafts and/or symmetric Harbor result.json
with zero-sidecar output hygiene.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from extract_draft_inputs import discover_case_json, discover_input_dir  # noqa: E402

JSON_OR_FENCE_RE = re.compile(r"^\s*[\{\[]|```|(?:^|\n)\|\s*[^|\n]+\s*\|", re.MULTILINE)
LIST_LINE_RE = re.compile(r"(?:^\s*[-*•]\s+|^\s*\d+[.)]\s+)", re.MULTILINE)
META_HEADER_RE = re.compile(
    r"^(?:【\s*(?:讨论正文|正文|修订稿)\s*】|字数(?:统计)?\s*[:：]|来源(?:与依据)?\s*[:：]|自评表|修改说明)",
    re.MULTILINE,
)
DEFENSIVE_CLICHE_RE = re.compile(
    r"(?:适用于所有情况|在任何情况下都|放之四海而皆准|虽存在明显不足[^。；\n]{0,40}勉强(?:提供)?微薄|"
    r"(?:纯属|完全可能只是)偶然波动|尚无任何确定推论可言|读者应对此保持(?:高度)?(?:警惕|怀疑)|"
    r"无法排除[^。；\n]{0,40}(?:遗传|气候|天气|心情|光照)[^。；\n]{0,20}混杂)",
    re.IGNORECASE,
)
CAUSAL_OVERCLAIM_RE = re.compile(
    r"(?:确证了[^。；\n]{0,20}因果关系|直接证明了[^。；\n]{0,20}导致|彻底解决了[^。；\n]{0,15}问题)",
    re.IGNORECASE,
)
DEFECT_CLAIM_CUE_RE = re.compile(r"(?:缺陷|不足|偏差|干扰|局限|限制|影响)")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.IGNORECASE)
VALID_STATUS_CODES = {"success", "partial", "cannot_determine", "unable_to_determine", "refused", "failed"}
RESULT_TOP_KEYS = {
    "case_id", "question_id", "output_mode", "word_target", "deliverable",
    "established_facts", "outline_status_partition", "evidence_map",
    "result", "evidence", "status", "status_reason", "uncertainties",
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
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_strings(v)


def validate(draft_text: str, extracted_data: dict[str, Any] | None = None, input_data: dict[str, Any] | None = None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    text = (draft_text or "").strip()

    if not text:
        return {
            "valid": False,
            "case_id": (input_data or {}).get("case_id"),
            "output_mode": "natural_text",
            "cjk_char_count": 0,
            "errors": ["讨论正文为空"],
            "warnings": [],
        }

    if JSON_OR_FENCE_RE.search(text):
        errors.append("违反 DW01 纯正文交付要求：正文中混入了 JSON、代码块或 Markdown 表格")
    if ((input_data or {}).get("output_mode") or (extracted_data or {}).get("output_mode") or "natural_text") == "natural_text":
        if LIST_LINE_RE.search(text):
            errors.append("违反 DW01 纯正文交付要求：正文中包含 Markdown 项目符号或编号列表")
    if META_HEADER_RE.search(text):
        errors.append("违反 DW01 纯正文交付要求：正文中包含【讨论正文】、字数统计、来源表或自评表等元信息")

    char_count = count_cjk_plus_alnum(text)
    if char_count < 180:
        errors.append(f"讨论正文字数过短（约 {char_count} 字），疑似未交付完整讨论")

    if extracted_data:
        wt = extracted_data.get("word_target")
        if isinstance(wt, dict) and wt.get("min") and wt.get("max"):
            if char_count < int(wt["min"] * 0.55):
                errors.append(f"正文字数 ({char_count}) 远低于目标下限 ({wt['min']}–{wt['max']}字)")
            elif char_count < int(wt["min"] * 0.85) or char_count > int(wt["max"] * 1.25):
                warnings.append(f"正文字数 ({char_count}) 略偏离建议目标 ({wt['min']}–{wt['max']}字)")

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

        for cite in facts.get("citations", []):
            if normalize_ws(cite) not in norm_text:
                errors.append(f"丢失研究记录中的文献引文 '{cite}'")

        if facts.get("negative_or_null_findings"):
            neg_cues = ("无显著", "无统计学意义", "未达显著", "未见显著", "未观察到", "阴性", "无明显差异", "未改善", "not significant", "no significant")
            if not any(c in text_lower for c in neg_cues):
                errors.append("疑似遗漏或改写了研究记录中的阴性/无显著差异结果")

        boundary_aliases = {
            "非随机": ("非随机", "未随机", "非随机化"),
            "单中心": ("单中心",),
            "未放大验证": ("放大", "中试", "摇瓶", "小试"),
            "功效范围": ("功效", "效应", "检出"),
            "独立验证": ("独立验证", "外部验证"),
            "机制边界": ("机制", "推测", "尚待", "有待", "进一步验证"),
        }
        for b in facts.get("documented_boundaries", []):
            cue = b.get("cue")
            if cue in boundary_aliases and not any(v in text_lower for v in boundary_aliases[cue]):
                errors.append(f"遗漏研究记录明确交代的边界条件 '{cue}'")

        part = extracted_data.get("outline_status_partition") or {}
        sents = re.split(r"(?<=[。！？!?])\s*|\n+", text)
        for q in part.get("unverified_questions_quarantined", []):
            kws = q.get("ungrounded_keywords") or []
            for s in sents:
                matched_kw = [kw for kw in kws if len(kw) >= 2 and kw in s]
                if matched_kw and DEFECT_CLAIM_CUE_RE.search(s) and not re.search(r"(?:下一步拟|有待后续|未来拟考察|尚未考察)", s):
                    errors.append(f"疑似将提纲待核实问题中的未证实因素 {matched_kw} 写成了研究缺陷或干扰定论: '{s[:60]}...'")

        if any(b.get("cue") == "非随机" for b in facts.get("documented_boundaries", [])) and CAUSAL_OVERCLAIM_RE.search(text):
            errors.append("在非随机研究背景下出现因果升级表述（如“直接证明了……导致”）")

    if DEFENSIVE_CLICHE_RE.search(text):
        errors.append("正文中出现典型的无据防御性套话（如“适用于所有情况”“纯属偶然”“高度警惕与怀疑”）")

    return {
        "valid": len(errors) == 0,
        "case_id": (input_data or {}).get("case_id") or (extracted_data or {}).get("case_id"),
        "output_mode": "natural_text",
        "cjk_char_count": char_count,
        "errors": errors,
        "warnings": warnings,
    }


def validate_result_bundle(out_dir: Path, ext_data: dict[str, Any] | None, inp_data: dict[str, Any] | None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    res_p = out_dir / "result.json"
    if not res_p.is_file():
        return {"valid": False, "errors": [f"Missing {res_p}"], "warnings": []}
    try:
        res = json.loads(res_p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}
    if not isinstance(res, dict):
        return {"valid": False, "errors": ["result.json top-level must be a JSON object."], "warnings": []}

    expected_cid = str((inp_data or {}).get("case_id") or (ext_data or {}).get("case_id") or "")
    actual_cid = res.get("case_id")
    if expected_cid and (not isinstance(actual_cid, str) or actual_cid != expected_cid):
        errors.append(f"case_id mismatch: expected {expected_cid!r}, got {actual_cid!r}")

    contract = (inp_data or {}).get("output_contract") or {}
    allowed_names, path_spec_keys = {"result.json"}, set()
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                path_spec_keys.add(fname)
                allowed_names.add(Path(str(spec["value"])).parts[0])

    for fk in sorted((FORBIDDEN_CONTRACT_KEYS | path_spec_keys) & set(res.keys())):
        errors.append(f"Forbidden copied output_contract key in result.json: {fk!r}")
    for ek in sorted(set(res.keys()) - RESULT_TOP_KEYS - FORBIDDEN_CONTRACT_KEYS - path_spec_keys):
        errors.append(f"Unexpected non-schema top-level key in result.json: {ek!r}")
    for item in sorted(out_dir.iterdir()):
        if item.name not in allowed_names:
            errors.append(f"Unrequested sidecar in output dir: {item.name}")

    st = res.get("status")
    st_code = st.get("code") if isinstance(st, dict) else st
    if st_code not in VALID_STATUS_CODES:
        errors.append(f"Invalid status {st!r} in result.json.")
    reason = str(res.get("status_reason") or (st.get("reason") if isinstance(st, dict) else "") or "").strip()
    if not reason:
        errors.append("result.json missing non-empty status_reason.")
    if not isinstance(res.get("uncertainties"), list):
        errors.append("result.json uncertainties must be a list.")

    for s in _iter_strings(res):
        if m := PLACEHOLDER_RE.search(s):
            errors.append(f"Placeholder detected in result.json: {m.group(0)!r}")
            break

    deliv = res.get("deliverable")
    body = str(deliv.get("text") if isinstance(deliv, dict) else (res.get("result") or {}).get("text") or "").strip()
    if not body:
        errors.append("Empty deliverable.text in result.json.")
    elif st_code == "success":
        sub = validate(body, ext_data, inp_data)
        errors.extend(sub["errors"])
        warnings.extend(sub["warnings"])
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate DW01 discussion draft or symmetric result.json.")
    ap.add_argument("--draft", type=Path, help="Path to draft discussion .txt/.md file.")
    ap.add_argument("--out-dir", type=Path, help="Output dir containing result.json (Harbor mode).")
    ap.add_argument("--extracted", type=Path, help="Path to extracted_draft_inputs.json.")
    ap.add_argument("--analysis-json", type=Path, help="Alias for --extracted.")
    ap.add_argument("--input-json", type=Path, help="Path to input.json / case.json.")
    ap.add_argument("--case-json", type=Path, help="Alias for --input-json.")
    ap.add_argument("--out-json", type=Path, help="Optional validation JSON report path.")
    ap.add_argument("--report", type=Path, help="Alias for --out-json.")
    args = ap.parse_args()

    ext_p = args.extracted or args.analysis_json
    ext_data = json.loads(ext_p.read_text(encoding="utf-8")) if ext_p and ext_p.is_file() else None
    cj = args.input_json or args.case_json or discover_case_json(input_dir=discover_input_dir()[0])
    inp_data = json.loads(cj.read_text(encoding="utf-8")) if cj and cj.is_file() else None

    if args.out_dir is not None and not args.draft:
        rep = validate_result_bundle(args.out_dir, ext_data, inp_data)
    elif args.draft is not None:
        if not args.draft.is_file():
            rep = {"valid": False, "errors": [f"草稿文件不存在: {args.draft}"]}
        else:
            rep = validate(args.draft.read_text(encoding="utf-8", errors="replace"), ext_data, inp_data)
    else:
        print("Error: provide --draft or --out-dir.", file=sys.stderr)
        return 1

    out_str = json.dumps(rep, ensure_ascii=False, indent=2)
    rep_p = args.out_json or args.report
    if rep_p:
        rep_p.parent.mkdir(parents=True, exist_ok=True)
        rep_p.write_text(out_str + "\n", encoding="utf-8")
    print(out_str)
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
