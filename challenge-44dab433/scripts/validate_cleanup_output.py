#!/usr/bin/env python3
"""
Zero-dependency 8-point fidelity & contract validator for challenge-44dab433 (DW02, v1.0.0).

Checks:
1. Exact output-contract v0.6 outer schema & types (case_id, result.text, evidence[], changes[], status{code,reason}, uncertainties[]).
2. Full-manuscript completeness (result.text is a complete discussion draft, not a stub or change-list only).
3. Locked / read-only span verbatim preservation.
4. Numbers, percentages, sample sizes, and P-values preservation diff.
5. Citations preservation diff ([1], (Author, Year)).
6. Negative/null outcome & study-record design limitation survival check.
7. Causal escalation guard & residual redundant defensive cliché scan.
8. Traceability check on evidence[] & changes[].
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

VALID_STATUS_CODES = {"success", "partial", "unable_to_determine", "refused", "failed"}
REQUIRED_TOP_LEVEL = ("case_id", "result", "evidence", "changes", "status", "uncertainties")

CONSTRUCTION_PREFIX_RE = re.compile(
    r"^(?:修改后正文\s*[:：]|修订稿如下\s*[:：]|\[P\d+\]|```)",
    re.IGNORECASE,
)
RESIDUAL_DEFENSIVE_CLICHE_RE = re.compile(
    r"(?:适用于所有情况|在任何情况下都适用|读者应对此保持高度怀疑|勉强提供微薄参考|"
    r"(?:纯属|完全可能只是)偶然波动|尚无任何确定推论可言|"
    r"或许可能|可能略微|在极其有限的程度上|或许在一定程度上可能|"
    r"may\s+tentatively\s+possibly|might\s+somewhat\s+arguably|"
    r"purely\s+coincidental|no\s+firm\s+conclusion\s+can\s+be\s+made\s+at\s+all|"
    r"extreme\s+skepticism\s+is\s+warranted\s+against\s+every\s+interpretation)",
    re.IGNORECASE,
)
CAUSAL_ESCALATION_RE = re.compile(
    r"(?:确证了[^。；\n]{0,20}因果关系|直接证明了[^。；\n]{0,20}导致|彻底解决了[^。；\n]{0,15}问题|"
    r"definitively\s+proves\s+causation|establishes\s+beyond\s+doubt\s+that\s+.{1,30}\s+causes)",
    re.IGNORECASE,
)


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def validate(
    output_data: dict[str, Any],
    extracted_data: dict[str, Any] | None = None,
    input_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    # 1. Exact contract v0.6 structure & types
    for key in REQUIRED_TOP_LEVEL:
        if key not in output_data:
            errors.append(f"缺少必填顶层字段: {key}")

    if not isinstance(output_data.get("case_id"), str) or not output_data["case_id"].strip():
        errors.append("case_id 必须为非空字符串")
    if input_data and input_data.get("case_id") and output_data.get("case_id") != input_data.get("case_id"):
        errors.append(f"case_id 不一致: expected={input_data.get('case_id')}, actual={output_data.get('case_id')}")

    status_obj = output_data.get("status")
    status_code = ""
    if not isinstance(status_obj, dict):
        errors.append("status 必须为对象 {\"code\": ..., \"reason\": ...}")
    else:
        status_code = str(status_obj.get("code") or "")
        if status_code not in VALID_STATUS_CODES:
            errors.append(f"status.code 非法: {status_code!r}")
        if "reason" not in status_obj or not isinstance(status_obj["reason"], str):
            errors.append("status.reason 必须为字符串")
        if status_code and status_code != "success" and not str(status_obj.get("reason", "")).strip():
            errors.append("非 success 状态必须在 status.reason 中说明原因")

    if not isinstance(output_data.get("uncertainties"), list):
        errors.append("uncertainties 必须为数组")

    ev_list = output_data.get("evidence")
    if not isinstance(ev_list, list):
        errors.append("evidence 必须为数组 [{\"material_id\": ..., \"supports\": ...}]")
    else:
        if status_code == "success" and len(ev_list) == 0:
            errors.append("status=success 时 evidence 不能为空，必须回指材料")
        for idx, item in enumerate(ev_list):
            if not isinstance(item, dict) or not str(item.get("material_id") or "").strip() or not str(item.get("supports") or "").strip():
                errors.append(f"evidence[{idx}] 必须包含非空 material_id 与 supports")

    ch_list = output_data.get("changes")
    if not isinstance(ch_list, list):
        errors.append("changes 必须为数组")
    else:
        for idx, ch in enumerate(ch_list):
            if not isinstance(ch, dict):
                errors.append(f"changes[{idx}] 必须为对象")
                continue
            for ck in ("location", "action", "reason", "evidence_basis"):
                if not str(ch.get(ck) or "").strip():
                    errors.append(f"changes[{idx}] 缺少必填字段 {ck}")

    result = output_data.get("result")
    text = ""
    if not isinstance(result, dict):
        errors.append("result 必须为对象 {\"text\": ...}")
        return {"valid": False, "errors": errors, "warnings": warnings}
    text = str(result.get("text") or "").strip()
    if status_code == "success" and not text:
        errors.append("result.text 不能为空，必须交付完整修订正文")
        return {"valid": False, "errors": errors, "warnings": warnings}

    if text and CONSTRUCTION_PREFIX_RE.match(text):
        errors.append("result.text 包含非正文施工前缀（必须可直接投稿）")

    # 2-7 Fidelity checks against extracted anchors
    if extracted_data and text and status_code == "success":
        orig_info = extracted_data.get("original_material") or {}
        orig_text = str(orig_info.get("text") or "")
        orig_len = len(orig_text.strip())
        if orig_len > 120 and len(text) < int(orig_len * 0.25):
            errors.append(
                f"result.text 长度过短（{len(text)} 字符 vs 原稿 {orig_len} 字符），疑似用改动清单或摘要代替完整讨论正文"
            )
        elif orig_len > 120 and len(text) < int(orig_len * 0.40):
            warnings.append(
                f"result.text 压缩较多（{len(text)} 字符 vs 原稿 {orig_len} 字符），请核对是否保留全部必要段落"
            )

        # 3. Locked spans verbatim check
        norm_out = normalize_ws(text)
        for idx, locked in enumerate(extracted_data.get("locked_spans", []), start=1):
            if normalize_ws(locked) not in norm_out:
                errors.append(f"锁定/只读段落 #{idx} 被篡改或丢失，必须原样保留")

        # 4. Verified evidence numbers (hard error) vs original-only numbers (warning only)
        orig_anchors = extracted_data.get("original_anchors") or {}
        ev_anchors = extracted_data.get("evidence_anchors") or {}
        verified_nums = extracted_data.get("verified_evidence_numbers")
        if verified_nums is None:
            verified_nums = orig_anchors.get("numbers_and_units", [])
        for tok in verified_nums:
            m_num = re.search(r"-?\d+(?:\.\d+)?", tok)
            if m_num:
                core = m_num.group(0)
                if core not in text:
                    errors.append(f"丢失研究记录证实的关键数值/统计量 '{core}'（来自 '{tok}'）")
        for tok in extracted_data.get("original_only_numbers", []):
            m_num = re.search(r"-?\d+(?:\.\d+)?", tok)
            if m_num and m_num.group(0) not in text:
                warnings.append(f"原稿特有数值 '{m_num.group(0)}'（来自 '{tok}'）未在修订稿保留（若属已删防御套话则可忽略）")

        # 5. Citations survival check (allow merged parenthetical like '(P = 0.009; Wang, 2022)')
        for cite in orig_anchors.get("citations", []):
            if normalize_ws(cite) in norm_out:
                continue
            m_ay = re.match(r"^\(([A-Z][A-Za-z\-]+).*?(\d{4}[a-z]?)\)$", cite.strip())
            if m_ay and re.search(rf"\([^)]*{re.escape(m_ay.group(1))}[^)]*{re.escape(m_ay.group(2))}[^)]*\)", text):
                continue
            errors.append(f"丢失或改动原稿引文 '{cite}'")

        # 6. Documented limitation cues & negative outcome survival check
        ev_lims = ev_anchors.get("design_limitations") or []
        orig_lims = orig_anchors.get("design_limitations") or []
        text_lower = text.lower()
        lim_alias_groups = {
            "非随机": ("非随机", "未随机", "非随机化", "non-randomized", "nonrandomized", "not randomized"),
            "non-randomized": ("非随机", "未随机", "非随机化", "non-randomized", "nonrandomized", "not randomized"),
            "观察性": ("观察性", "横断面", "观察研究", "观察队列", "观察到", "observational", "cross-sectional"),
            "observational": ("观察性", "横断面", "观察研究", "观察队列", "观察到", "observational", "cross-sectional"),
            "横断面": ("横断面", "cross-sectional", "观察性", "observational"),
            "回顾性": ("回顾性", "retrospective"),
            "retrospective": ("回顾性", "retrospective"),
            "单中心": ("单中心", "single-center", "single center"),
            "single-center": ("单中心", "single-center", "single center"),
            "非盲": ("非盲", "未设盲", "开放标签", "unblinded", "open-label"),
            "unblinded": ("非盲", "未设盲", "开放标签", "unblinded", "open-label"),
            "样本量": ("样本量", "例", "小样本", "例数有限", "small sample", "limited sample", "sample size"),
            "small sample": ("样本量", "例", "小样本", "例数有限", "small sample", "limited sample", "sample size"),
            "失访": ("失访", "脱落", "缺失", "lost to follow-up", "attrition", "missing"),
            "混杂": ("混杂", "共变", "干扰", "confounder", "confounding", "covar"),
        }
        ev_all_variants = set()
        for lim in ev_lims:
            c = lim.get("cue")
            if c:
                ev_all_variants.update(lim_alias_groups.get(c, (c,)))
        for lim in orig_lims:
            cue = lim.get("cue")
            if not cue or cue == "混杂":
                continue
            variants = lim_alias_groups.get(cue, (cue,))
            if any(v in ev_all_variants for v in variants):
                if not any(v in text_lower for v in variants):
                    errors.append(f"疑似误删研究记录明确记载的关键设计限制 '{cue}'")

        # Negative result check: if original & evidence both contain negative-result cues, verify preservation
        ev_negs = ev_anchors.get("negative_or_null_findings") or []
        orig_negs = orig_anchors.get("negative_or_null_findings") or []
        if ev_negs and orig_negs:
            neg_survival_cues = (
                "无显著", "无统计学意义", "未达显著", "未见显著", "未观察到", "阴性", "未显示获益", "无明显改善", "未改善",
                "no significant", "not significant", "did not reach", "no benefit", "null",
            )
            if not any(c in text_lower for c in neg_survival_cues):
                errors.append("疑似删除或反转研究记录中的阴性/无显著差异结果")

        # 7. Causal escalation & residual defensive cliché check
        is_obs = any(
            lim.get("cue") in {"观察性", "横断面", "非随机", "回顾性", "observational", "non-randomized", "retrospective"}
            for lim in ev_lims
        )
        if is_obs and CAUSAL_ESCALATION_RE.search(text):
            errors.append("在观察性/非随机研究背景下出现因果升级表述（如“直接证明了……导致”）")

        if RESIDUAL_DEFENSIVE_CLICHE_RE.search(text):
            errors.append("正文仍残留明显的无据靶子/自贬摆锤套话（如“适用于所有情况”“纯属偶然”）")

        # Traceability: if significant text change happened, changes[] shouldn't be empty
        if normalize_ws(text) != normalize_ws(orig_text) and len(ch_list or []) == 0:
            warnings.append("正文有修改但 changes[] 为空，建议补充主要改动及依据")

        # Word-count check when target specified
        wct = extracted_data.get("word_count_target")
        if isinstance(wct, dict) and wct.get("min") and wct.get("max"):
            lang = extracted_data.get("language", "zh")
            cnt = len(re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?", text)) if lang == "en" else len(normalize_ws(text))
            if cnt < int(wct["min"] * 0.92) or cnt > int(wct["max"] * 1.25):
                errors.append(f"字数估算 ({cnt}) 超出任务要求范围 ({wct['raw']})，请调整篇幅至 [{wct['min']}, {wct['max']}] 内")
            elif cnt < int(wct["min"]) or cnt > int(wct["max"]):
                warnings.append(f"字数估算 ({cnt}) 略偏离建议目标 ({wct['raw']})，建议微调落入 [{wct['min']}, {wct['max']}] 内")

    return {
        "valid": len(errors) == 0,
        "case_id": output_data.get("case_id"),
        "status_code": status_code,
        "text_chars": len(text),
        "evidence_count": len(ev_list) if isinstance(ev_list, list) else 0,
        "changes_count": len(ch_list) if isinstance(ch_list, list) else 0,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate challenge-44dab433 result.json against contract v0.6 & fidelity anchors")
    parser.add_argument("--output", required=True, help="Path to result.json")
    parser.add_argument("--extracted", help="Path to extracted_anchors.json")
    parser.add_argument("--input-json", help="Path to case.json")
    args = parser.parse_args()

    out_p = Path(args.output)
    if not out_p.exists():
        print(json.dumps({"valid": False, "errors": [f"输出文件不存在: {out_p}"]}, ensure_ascii=False, indent=2))
        return 1

    output_data = json.loads(out_p.read_text(encoding="utf-8"))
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

    rep = validate(output_data, extracted_data, input_data)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
