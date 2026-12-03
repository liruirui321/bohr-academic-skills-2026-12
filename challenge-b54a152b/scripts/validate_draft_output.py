#!/usr/bin/env python3
"""
Zero-dependency 8-point validator for challenge-b54a152b (DW01: natural_text Discussion Draft, v1.0.0).

Checks:
1. Natural prose cleanliness (NO JSON wrapper, NO markdown tables/code fences, NO meta headers/word-count report).
2. Non-empty substantive CJK discussion body within reasonable word-count window.
3. Verified key numbers (point estimates, intervals, P-values, sample sizes) survival check.
4. Citations survival check.
5. Negative/null outcome preservation check.
6. Documented boundary survival check (e.g. 非随机, 未放大验证, 功效范围).
7. Outline unverified-question quarantine check (prevents ungrounded outline guesses from becoming stated defects).
8. Redundant defensive hedging cliché & observational causal-escalation scan.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

JSON_OR_FENCE_RE = re.compile(r"^\s*[\{\[]|```|(?:^|\n)\|\s*[^|\n]+\s*\|", re.MULTILINE)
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


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def count_cjk_plus_alnum(text: str) -> int:
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    words = len(re.findall(r"[A-Za-z0-9]+(?:\.[0-9]+)?", text))
    return cjk + words


def validate(
    draft_text: str,
    extracted_data: dict[str, Any] | None = None,
    input_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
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

    # 1. Pure natural prose check (no JSON, tables, code fences, or meta headers)
    if JSON_OR_FENCE_RE.search(text):
        errors.append("违反 DW01 纯正文交付要求：正文中混入了 JSON、代码块或 Markdown 表格")
    if META_HEADER_RE.search(text):
        errors.append("违反 DW01 纯正文交付要求：正文中包含【讨论正文】、字数统计、来源表或自评表等元信息")

    char_count = count_cjk_plus_alnum(text)
    if char_count < 180:
        errors.append(f"讨论正文字数过短（约 {char_count} 字），疑似未交付完整讨论")

    # 2. Target word range check (warning if mildly outside, error if drastically outside <55% min)
    if extracted_data:
        wt = extracted_data.get("word_target")
        if isinstance(wt, dict) and wt.get("min") and wt.get("max"):
            if char_count < int(wt["min"] * 0.55):
                errors.append(f"正文字数 ({char_count}) 远低于目标下限 ({wt['min']}–{wt['max']}字)")
            elif char_count < int(wt["min"] * 0.85) or char_count > int(wt["max"] * 1.25):
                warnings.append(f"正文字数 ({char_count}) 略偏离建议目标 ({wt['min']}–{wt['max']}字)")

        facts = extracted_data.get("established_facts") or {}
        norm_text = normalize_ws(text)
        text_lower = text.lower()

        # 3. Verified quantitative anchors survival (point estimates, intervals, P-values)
        core_seen: set[str] = set()
        for tok in facts.get("verified_numbers", []):
            for m in re.finditer(r"-?\d+(?:\.\d+)?", tok):
                core = m.group(0)
                if core in core_seen:
                    continue
                core_seen.add(core)
                if core not in text:
                    errors.append(f"丢失研究记录中的关键数值/点估计或区间端点 '{core}'（来自 '{tok}'）")

        # 4. Citations survival
        for cite in facts.get("citations", []):
            if normalize_ws(cite) not in norm_text:
                errors.append(f"丢失研究记录中的文献引文 '{cite}'")

        # 5. Negative findings survival
        if facts.get("negative_or_null_findings"):
            neg_cues = ("无显著", "无统计学意义", "未达显著", "未见显著", "未观察到", "阴性", "无明显差异", "未改善", "not significant", "no significant")
            if not any(c in text_lower for c in neg_cues):
                errors.append("疑似遗漏或改写了研究记录中的阴性/无显著差异结果")

        # 6. Documented real boundaries survival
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
            if cue and cue in boundary_aliases:
                if not any(v in text_lower for v in boundary_aliases[cue]):
                    errors.append(f"遗漏研究记录明确交代的边界条件 '{cue}'")

        # 7. Quarantine check: unverified outline questions must not become stated defects in text
        part = extracted_data.get("outline_status_partition") or {}
        sents = re.split(r"(?<=[。！？!?])\s*|\n+", text)
        for q in part.get("unverified_questions_quarantined", []):
            kws = q.get("ungrounded_keywords") or []
            for s in sents:
                matched_kw = [kw for kw in kws if len(kw) >= 2 and kw in s]
                if matched_kw and DEFECT_CLAIM_CUE_RE.search(s):
                    # Allow only if explicitly framed as future exploration/unverified plan
                    if not re.search(r"(?:下一步拟|有待后续|未来拟考察|尚未考察)", s):
                        errors.append(
                            f"疑似将提纲待核实问题中的未证实因素 {matched_kw} 写成了研究缺陷或干扰定论: '{s[:60]}...'"
                        )

        # Check causal escalation if non-randomized
        is_non_rand = any(b.get("cue") == "非随机" for b in facts.get("documented_boundaries", []))
        if is_non_rand and CAUSAL_OVERCLAIM_RE.search(text):
            errors.append("在非随机研究背景下出现因果升级表述（如“直接证明了……导致”）")

    # 8. Redundant defensive cliché check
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate DW01 natural_text discussion draft")
    parser.add_argument("--draft", required=True, help="Path to draft discussion .txt/.md file")
    parser.add_argument("--extracted", help="Path to extracted_draft_inputs.json")
    parser.add_argument("--input-json", help="Path to input.json / case.json")
    parser.add_argument("--out-json", help="Optional path to save validation JSON report (inside /app/work)")
    args = parser.parse_args()

    dp = Path(args.draft)
    if not dp.exists():
        rep = {"valid": False, "errors": [f"草稿文件不存在: {dp}"]}
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 1

    draft_text = dp.read_text(encoding="utf-8", errors="replace")
    ext_data = json.loads(Path(args.extracted).read_text(encoding="utf-8")) if args.extracted and Path(args.extracted).exists() else None
    inp_data = json.loads(Path(args.input_json).read_text(encoding="utf-8")) if args.input_json and Path(args.input_json).exists() else None

    rep = validate(draft_text, ext_data, inp_data)
    out_str = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out_json:
        Path(args.out_json).write_text(out_str + "\n", encoding="utf-8")
    print(out_str)
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
