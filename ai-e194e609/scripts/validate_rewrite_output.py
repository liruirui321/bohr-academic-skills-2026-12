#!/usr/bin/env python3
"""
Zero-dependency 8-point fidelity & contract validator for ai-e194e609 result.json (v1.0.0).

Checks:
1. Required outer 5 fields, dynamic output_contract, and evidence reproducibility metadata.
2. 1-to-1 target_id coverage (E01-E08/E09, no missing, no duplicates, no unnumbered edits).
3. Numeric/threshold preservation diff against extracted fact_anchors.
4. Citation preservation diff against extracted fact_anchors.
5. Epistemic status escalation guard (prevents turning proposed/pending/constructed into completed).
6. Language consistency check (English targets must remain in English).
7. Drop-in cleanliness & AI-tell residue check on replacement_text.
8. Fidelity checklist completeness check.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REQUIRED_TOP_LEVEL = ("case_id", "result", "evidence", "status", "uncertainties")
VALID_STATUSES = {"成功", "部分完成", "无法判断", "失败"}
VALID_ACTIONS = {"保真改写", "原样保留"}
VALID_CHECK_STATUSES = {"通过", "需作者复核"}
REQUIRED_ITEM_FIELDS = (
    "target_id",
    "action",
    "language",
    "original_excerpt",
    "replacement_text",
    "issues_addressed",
    "fidelity_checklist",
)
REQUIRED_CHECKLIST_FIELDS = (
    "facts_and_numbers",
    "research_status",
    "citations_and_attribution",
    "scope_and_negation",
    "claim_strength",
    "pending_review_items",
    "check_status",
)
NON_DROPIN_PREFIX_RE = re.compile(
    r"^(?:改写稿\s*[:：]|替换稿\s*[:：]|建议改为\s*[:：]|修改后文本\s*[:：]|"
    r"[\[\(【]?\s*E\d{2}\s*[\]\)】]?\s*[:：｜]|```)",
    re.IGNORECASE,
)
STUBBORN_AI_TELL_RE = re.compile(
    r"(不仅[^。；\n]{1,35}更(?:是|在于)|显而易见|总而言之|不言而喻|里程碑式|"
    r"不容忽视|至关重要|具有重要(?:的)?(?:工程|学术|理论|实践)?意义|不可或缺|"
    r"从本质上看|客观而言|值得注意的|再次印证|"
    r"填补了[^。；\n]{0,20}空白|delve\s+into|it\s+is\s+worth\s+noting\s+that|"
    r"testament\s+to|pivotal\s+role|sheds\s+indispensable\s+light|"
    r"\bunequivocally\b|\buniversally\b|\bcrucially\b)",
    re.IGNORECASE,
)
COMPLETED_OVERRIDE_RE = re.compile(
    r"(已完成验证|已全面证实|已经彻底解决|has\s+been\s+fully\s+validated|"
    r"empirically\s+confirmed\s+in\s+practice|observed\s+in\s+real\s+classroom\s+recordings)",
    re.IGNORECASE,
)
PENDING_WORDS = (
    "拟",
    "待",
    "计划",
    "未开展",
    "尚未",
    "概念方案",
    "构造示例",
    "自述",
    "proposed",
    "planned",
    "pending",
    "to be",
    "not yet",
    "constructed",
    "illustrative",
    "self-reported",
    "perceived",
    "hypothetical",
)
LIMITATION_QUALIFIERS = (
    ("indiscriminately", ("indiscriminately", "without qualification", "uniformly", "broadly")),
    ("necessarily", ("necessarily", "in all cases", "automatically")),
    ("directly", ("directly", "immediately", "as written")),
    ("随意", ("随意", "笼统", "一概", "直接")),
    ("必然", ("必然", "必定", "必然地")),
)
NEGATION_CUES_RE = re.compile(r"\b(?:cannot|can't|not|never|unable\s+to)\b|(?:不可|不能|并非|并不|无法)", re.IGNORECASE)


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def extract_contract_fields(contract: Any) -> list[str]:
    if isinstance(contract, list):
        return [str(x) for x in contract if isinstance(x, str)]
    if isinstance(contract, dict):
        fields: list[str] = []
        for key in ("required_fields", "required", "fields"):
            val = contract.get(key)
            if isinstance(val, list):
                fields.extend(str(x) for x in val if isinstance(x, str))
        if not fields and isinstance(contract.get("properties"), dict):
            fields.extend(str(k) for k in contract["properties"].keys())
        return fields
    return []


def validate(
    output_data: dict[str, Any],
    extracted_data: dict[str, Any] | None = None,
    input_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    # 1. Outer 5 fields + evidence + dynamic output_contract
    for key in REQUIRED_TOP_LEVEL:
        if key not in output_data:
            errors.append(f"缺少必填顶层字段: {key}")

    if not isinstance(output_data.get("case_id"), str) or not output_data["case_id"].strip():
        errors.append("case_id 必须为非空字符串")
    if not isinstance(output_data.get("uncertainties"), list):
        errors.append("uncertainties 必须为数组")

    ev = output_data.get("evidence")
    if not isinstance(ev, dict):
        errors.append("evidence 必须为对象")
    else:
        for ek in ("source_file", "extractor_version", "target_index"):
            if ek not in ev or ev[ek] in (None, ""):
                errors.append(f"evidence 缺少必填字段: {ek}")

    if input_data:
        expected_case = input_data.get("case_id")
        if expected_case and output_data.get("case_id") != expected_case:
            errors.append(f"case_id 不一致: expected={expected_case}, actual={output_data.get('case_id')}")
        contract_fields = extract_contract_fields(input_data.get("output_contract"))
        result_obj = output_data.get("result") if isinstance(output_data.get("result"), dict) else {}
        for cf in contract_fields:
            if cf not in output_data and cf not in result_obj:
                errors.append(f"缺少 output_contract 要求字段: {cf}")

    status = output_data.get("status")
    if status not in VALID_STATUSES:
        errors.append(f"status 非法: {status!r}")

    result = output_data.get("result")
    if not isinstance(result, dict):
        errors.append("result 必须为对象")
        return {"valid": False, "errors": errors, "warnings": warnings}

    rewrites = result.get("rewrites")
    if not isinstance(rewrites, list):
        errors.append("result.rewrites 必须为数组")
        return {"valid": False, "errors": errors, "warnings": warnings}

    extracted_by_id: dict[str, dict[str, Any]] = {}
    if extracted_data:
        for t in extracted_data.get("targets", []):
            if isinstance(t, dict) and t.get("target_id"):
                extracted_by_id[t["target_id"]] = t

    seen_ids: list[str] = []
    rewritten_cnt = 0
    kept_cnt = 0

    for idx, item in enumerate(rewrites):
        if not isinstance(item, dict):
            errors.append(f"rewrites[{idx}] 必须为对象")
            continue
        tid = item.get("target_id")
        if not isinstance(tid, str) or not tid.strip():
            errors.append(f"rewrites[{idx}] 缺少有效 target_id")
            tid = f"idx-{idx}"
        seen_ids.append(tid)

        for field in REQUIRED_ITEM_FIELDS:
            if field not in item or item[field] in (None, ""):
                errors.append(f"{tid}: 缺少必填字段 {field}")

        action = item.get("action")
        if action not in VALID_ACTIONS:
            errors.append(f"{tid}: action 非法: {action!r}")
        elif action == "保真改写":
            rewritten_cnt += 1
        else:
            kept_cnt += 1

        rep = str(item.get("replacement_text") or "").strip()
        orig = str(item.get("original_excerpt") or "").strip()

        # 7. Drop-in guard & AI tell check
        if rep and NON_DROPIN_PREFIX_RE.match(rep):
            errors.append(f"{tid}: replacement_text 包含非正文前缀（必须可直接粘贴替换）")
        if action == "保真改写" and rep and STUBBORN_AI_TELL_RE.search(rep):
            errors.append(f"{tid}: replacement_text 仍残留明显 AI 套话模板")

        # Compare against extracted fact_anchors
        src = extracted_by_id.get(tid)
        if src:
            fa = src.get("fact_anchors") or {}
            # 3. Numeric preservation diff
            for num_token in fa.get("numbers_and_units", []):
                m_num = re.search(r"\d+(?:\.\d+)?", num_token)
                if m_num:
                    core_num = m_num.group(0)
                    if core_num not in rep:
                        errors.append(f"{tid}: 丢失原段关键数字/阈值 '{core_num}'（来自 '{num_token}'）")

            # 4. Citation preservation diff
            rep_norm = normalize_ws(rep)
            for cite in fa.get("citations", []):
                if normalize_ws(cite) not in rep_norm:
                    errors.append(f"{tid}: 丢失或改动原段引文 '{cite}'")

            # 5. Epistemic status guard
            ep_markers = fa.get("epistemic_status_markers", [])
            if ep_markers and rep:
                rep_lower = rep.lower()
                if COMPLETED_OVERRIDE_RE.search(rep):
                    errors.append(f"{tid}: replacement_text 疑似将拟开展/待验证/示例改写为已完成或已实证状态")
                if not any(pw.lower() in rep_lower for pw in PENDING_WORDS):
                    errors.append(
                        f"{tid}: 原段含研究状态限定 {ep_markers}，但 replacement_text 未保留任何相应状态限定词"
                    )

            # 6. Language consistency check
            expected_lang = fa.get("detected_language", "zh")
            if expected_lang == "en" and rep:
                cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", rep))
                if cjk_chars / max(1, len(rep)) > 0.05:
                    errors.append(f"{tid}: 英文原段禁止翻译为中文（检测到 {cjk_chars} 个中文字符）")

            # 6b. Negation/extrapolation qualifier preservation check
            orig_para = str(src.get("original_paragraph") or orig or "")
            if orig_para and rep and NEGATION_CUES_RE.search(orig_para) and NEGATION_CUES_RE.search(rep):
                orig_lower = orig_para.lower()
                rep_lower = rep.lower()
                for marker, accepted_forms in LIMITATION_QUALIFIERS:
                    if re.search(rf"(?<![a-z]){re.escape(marker)}(?![a-z])" if marker.isascii() else re.escape(marker), orig_lower):
                        if not any(
                            (re.search(rf"(?<![a-z]){re.escape(f)}(?![a-z])", rep_lower) if f.isascii() else f in rep_lower)
                            for f in accepted_forms
                        ):
                            errors.append(
                                f"{tid}: 原段否定/外推限定含 '{marker}'，改写保留否定却删去了限定副词，导致限制强度被擅自加重"
                            )

            # Original excerpt fidelity
            if orig and normalize_ws(orig) not in normalize_ws(src.get("original_paragraph", "")):
                warnings.append(f"{tid}: original_excerpt 与提取段落存在差异")

        # 8. Fidelity checklist completeness
        fc = item.get("fidelity_checklist")
        if not isinstance(fc, dict):
            errors.append(f"{tid}: fidelity_checklist 必须为对象")
        else:
            for ckey in REQUIRED_CHECKLIST_FIELDS:
                if ckey not in fc:
                    errors.append(f"{tid}: fidelity_checklist 缺少 {ckey}")
                elif ckey == "pending_review_items":
                    if not isinstance(fc[ckey], list):
                        errors.append(f"{tid}: pending_review_items 必须为数组")
                elif ckey == "check_status":
                    if fc[ckey] not in VALID_CHECK_STATUSES:
                        errors.append(f"{tid}: check_status 非法: {fc[ckey]!r}")
                elif not isinstance(fc[ckey], str) or not fc[ckey].strip():
                    errors.append(f"{tid}: fidelity_checklist.{ckey} 不能为空")

    if len(seen_ids) != len(set(seen_ids)):
        dups = sorted({x for x in seen_ids if seen_ids.count(x) > 1})
        errors.append(f"存在重复 target_id: {dups}")

    # 2. 1-to-1 coverage
    if extracted_data and status == "成功" and extracted_data.get("status") == "成功":
        expected_ids = list(extracted_by_id.keys())
        missing = [x for x in expected_ids if x not in seen_ids]
        extra = [x for x in seen_ids if x not in expected_ids]
        if missing:
            errors.append(f"漏改目标编号: {missing}")
        if extra:
            errors.append(f"越界修改未编号目标: {extra}")

    summary = result.get("summary")
    if isinstance(summary, dict):
        if summary.get("total_targets") != len(rewrites):
            warnings.append("summary.total_targets 与实际条数不一致")
        if summary.get("rewritten_count") != rewritten_cnt or summary.get("kept_count") != kept_cnt:
            warnings.append("summary 中 rewritten_count/kept_count 与逐项统计不一致")

    return {
        "valid": len(errors) == 0,
        "case_id": output_data.get("case_id"),
        "checked_targets": len(rewrites),
        "rewritten_count": rewritten_cnt,
        "kept_count": kept_cnt,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ai-e194e609 result.json")
    parser.add_argument("--output", required=True, help="Path to result.json")
    parser.add_argument("--extracted", help="Path to extracted_targets.json")
    parser.add_argument("--input-json", help="Path to case.json / input.json")
    args = parser.parse_args()

    out_path = Path(args.output)
    if not out_path.exists():
        print(json.dumps({"valid": False, "errors": [f"输出文件不存在: {out_path}"]}, ensure_ascii=False, indent=2))
        return 1

    output_data = json.loads(out_path.read_text(encoding="utf-8"))
    extracted_data = (
        json.loads(Path(args.extracted).read_text(encoding="utf-8"))
        if args.extracted and Path(args.extracted).exists()
        else None
    )
    input_data = (
        json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        if args.input_json and Path(args.input_json).exists()
        else None
    )

    report = validate(output_data, extracted_data, input_data)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
