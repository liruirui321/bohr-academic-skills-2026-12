#!/usr/bin/env python3
"""
Zero-dependency 8-point deterministic validator for ai-53cb5f80 result.json (v2.0).

Checks:
1. Required top-level fields (case_id, result, evidence, status, uncertainties).
2. Dynamic output_contract fields from input.json (when present).
3. Valid status enum ("成功", "部分完成", "无法判断", "失败").
4. Per-candidate required fields and strict binary verdict ("应修改" / "应保留").
5. 1-to-1 candidate_id match and verbatim source quote verification against extracted JSON.
6. Anti-rewrite redline check (forbids outputting rewritten/replacement prose).
7. Boundary protection check (clean_only + must_preserve for revise; protected_function for keep).
8. Context-link specificity & reproducibility evidence check (P#/T#/section anchor, no copy-paste).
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
VALID_VERDICTS = {"应修改", "应保留"}
REQUIRED_CANDIDATE_FIELDS = (
    "candidate_id",
    "observed_features",
    "verdict",
    "contextual_function",
    "traceable_evidence",
    "handling_direction",
    "boundary_protection",
)
REWRITE_FORBIDDEN_RE = re.compile(
    r"(改写稿\s*[:：]|替换稿\s*[:：]|建议改为\s*[:：]|修改后文本\s*[:：]|"
    r"改写如下\s*[:：]|改写为\s*[:：]|Rewrite\s*[:：]|Replacement\s*[:：])",
    re.IGNORECASE,
)
ANCHOR_REF_RE = re.compile(r"(?:P\d+|T\d+|第\s*[0-9一二三四五六七八九十]+\s*[节段章节表]|表格|段|节|引言|方法|结果|讨论|局限|伦理)")


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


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

    # 1. Top-level required keys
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
        for ek in ("source_file", "extractor_version", "candidate_index"):
            if ek not in ev or ev[ek] in (None, ""):
                errors.append(f"evidence 缺少必填字段: {ek}")

    # 2. Dynamic output_contract + case_id consistency
    if input_data:
        expected_case = input_data.get("case_id")
        if expected_case and output_data.get("case_id") != expected_case:
            errors.append(
                f"case_id 不一致: expected={expected_case}, actual={output_data.get('case_id')}"
            )
        contract_fields = extract_contract_fields(input_data.get("output_contract"))
        result_obj = output_data.get("result") if isinstance(output_data.get("result"), dict) else {}
        for cf in contract_fields:
            if cf not in output_data and cf not in result_obj:
                errors.append(f"缺少 output_contract 要求字段: {cf}")

    # 3. Status enum
    status = output_data.get("status")
    if status not in VALID_STATUSES:
        errors.append(f"status 非法: {status!r}，允许值: {sorted(VALID_STATUSES)}")

    result = output_data.get("result")
    if not isinstance(result, dict):
        errors.append("result 必须为对象")
        return {"valid": False, "errors": errors, "warnings": warnings}

    candidates = result.get("candidates")
    if not isinstance(candidates, list):
        errors.append("result.candidates 必须为数组")
        return {"valid": False, "errors": errors, "warnings": warnings}

    corpus_norm = ""
    expected_ids: list[str] = []
    if extracted_data:
        expected_ids = [
            c["candidate_id"]
            for c in extracted_data.get("candidates", [])
            if isinstance(c, dict) and c.get("candidate_id")
        ]
        all_texts = [
            b.get("text", "") for b in extracted_data.get("full_text_blocks", []) if isinstance(b, dict)
        ]
        for c in extracted_data.get("candidates", []):
            if isinstance(c, dict):
                all_texts.append(c.get("sentence_or_paragraph", ""))
        corpus_norm = normalize_ws("\n".join(all_texts))

    seen_ids: list[str] = []
    revise_cnt = 0
    keep_cnt = 0

    for idx, item in enumerate(candidates):
        if not isinstance(item, dict):
            errors.append(f"candidates[{idx}] 必须为对象")
            continue
        cid = item.get("candidate_id")
        if not isinstance(cid, str) or not cid.strip():
            errors.append(f"candidates[{idx}] 缺少有效 candidate_id")
            cid = f"idx-{idx}"
        seen_ids.append(cid)

        # 4. Per-candidate fields & strict binary verdict
        for field in REQUIRED_CANDIDATE_FIELDS:
            if field not in item or item[field] in (None, ""):
                errors.append(f"{cid}: 缺少必填字段 {field}")

        verdict = item.get("verdict")
        if verdict not in VALID_VERDICTS:
            errors.append(f"{cid}: verdict 必须严格为 '应修改' 或 '应保留'，当前为 {verdict!r}")
        elif verdict == "应修改":
            revise_cnt += 1
        else:
            keep_cnt += 1

        # Evidence sub-fields & verbatim quote + anchor check
        te = item.get("traceable_evidence")
        if not isinstance(te, dict):
            errors.append(f"{cid}: traceable_evidence 必须为对象")
        else:
            for sub in ("location", "quote", "context_link"):
                val = te.get(sub)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"{cid}: traceable_evidence.{sub} 不能为空")
            quote = te.get("quote")
            if isinstance(quote, str) and quote.strip() and corpus_norm:
                if normalize_ws(quote) not in corpus_norm:
                    errors.append(f"{cid}: traceable_evidence.quote 未在原稿文本中找到: {quote[:60]!r}")
            clink = str(te.get("context_link") or "")
            if clink and not ANCHOR_REF_RE.search(clink):
                errors.append(f"{cid}: traceable_evidence.context_link 必须包含具体原文锚点（如 P#/T#/节段名）")

        # 6. Anti-rewrite redline check
        obs_str = str(item.get("observed_features") or "")
        ctx_str = str(item.get("contextual_function") or "")
        hd_str = str(item.get("handling_direction") or "")
        for text_key, val in (
            ("handling_direction", hd_str),
            ("contextual_function", ctx_str),
            ("observed_features", obs_str),
        ):
            if val and REWRITE_FORBIDDEN_RE.search(val):
                errors.append(f"{cid}: {text_key} 涉嫌输出改写稿/替换文本，违反不改写原文红线")

        # 8. Prevent observed_features and contextual_function from being identical copy-paste
        if obs_str.strip() and normalize_ws(obs_str) == normalize_ws(ctx_str):
            errors.append(f"{cid}: observed_features 与 contextual_function 不得完全雷同复制")

        # 7. Boundary protection check
        bp = item.get("boundary_protection")
        if not isinstance(bp, dict):
            errors.append(f"{cid}: boundary_protection 必须为对象")
        elif verdict == "应修改":
            if not isinstance(bp.get("clean_only"), str) or not bp["clean_only"].strip():
                errors.append(f"{cid}: 判为'应修改'时 boundary_protection.clean_only 不能为空")
            if not isinstance(bp.get("must_preserve"), str) or not bp["must_preserve"].strip():
                errors.append(f"{cid}: 判为'应修改'时 boundary_protection.must_preserve 不能为空")
        elif verdict == "应保留":
            if not isinstance(bp.get("protected_function"), str) or not bp["protected_function"].strip():
                errors.append(f"{cid}: 判为'应保留'时 boundary_protection.protected_function 不能为空")

    if len(seen_ids) != len(set(seen_ids)):
        dups = sorted({x for x in seen_ids if seen_ids.count(x) > 1})
        errors.append(f"存在重复 candidate_id: {dups}")

    # 5. 1-to-1 candidate_id coverage check
    if extracted_data and status == "成功" and extracted_data.get("status") == "成功":
        missing = [x for x in expected_ids if x not in seen_ids]
        extra = [x for x in seen_ids if x not in expected_ids]
        if missing:
            errors.append(f"漏判候选 ID: {missing}")
        if extra:
            errors.append(f"越界新增未指定候选 ID: {extra}")

    summary = result.get("summary")
    if isinstance(summary, dict):
        if summary.get("total_candidates") != len(candidates):
            warnings.append("summary.total_candidates 与实际候选数不一致")
        if summary.get("revise_count") != revise_cnt or summary.get("keep_count") != keep_cnt:
            warnings.append("summary 中 revise_count/keep_count 与逐项统计不一致")

    return {
        "valid": len(errors) == 0,
        "case_id": output_data.get("case_id"),
        "checked_candidates": len(candidates),
        "revise_count": revise_cnt,
        "keep_count": keep_cnt,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ai-53cb5f80 result.json (v2.0)")
    parser.add_argument("--output", required=True, help="Path to result.json")
    parser.add_argument("--extracted", help="Path to extracted_candidates.json")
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
