#!/usr/bin/env python3
"""
Zero-dependency non-deadlocking 9-point validator for ai-53cb5f80 result.json (v2.2.0).

Checks symmetric outer keys, strict RFC-8259 JSON (no NaN/Infinity), corrupt/non-dict JSON
guards, dynamic output_contract, 1-to-1 candidate coverage, binary verdict, verbatim quote
& anchor refs, anti-rewrite redline, entity-anchored boundary_protection, and clean output dir.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REQUIRED_TOP_LEVEL = ("case_id", "status", "status_reason", "result", "evidence", "uncertainties")
VALID_STATUSES = {"success", "partial", "cannot_determine", "failed", "成功", "部分完成", "无法判断", "失败"}
SUCCESS_STATUSES = {"success", "成功"}
VALID_VERDICTS = {"应修改", "应保留"}
REQUIRED_CANDIDATE_FIELDS = (
    "candidate_id", "observed_features", "verdict", "contextual_function",
    "traceable_evidence", "handling_direction", "boundary_protection",
)
REWRITE_FORBIDDEN_RE = re.compile(
    r"(改写稿\s*[:：]|替换稿\s*[:：]|建议改为\s*[:：]|修改后文本\s*[:：]|"
    r"改写如下\s*[:：]|改写为\s*[:：]|Rewrite\s*[:：]|Replacement\s*[:：])",
    re.IGNORECASE,
)
ANCHOR_REF_RE = re.compile(r"(?:P\d+|T\d+|第\s*[0-9一二三四五六七八九十]+\s*[节段章节表]|表格|段|节|引言|方法|结果|讨论|局限|伦理)")
PLACEHOLDER_RE = re.compile(r"(?:__CORRUPT|\bTODO\b|\bTBD\b|placeholder)", re.IGNORECASE)
GENERIC_BP_ONLY_RE = re.compile(r"^(?:保留核心论题|保留上下文边界|保留原文边界|保持原样|保留信息)[。.]?$")


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _has_visible_files(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError:
        return False


def discover_case_json(explicit: str | None = None) -> Path | None:
    if explicit and Path(explicit).is_file():
        return Path(explicit).resolve()
    return next(
        (p.resolve() for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(d) for n in ("case.json", "input.json") if (p := d / n).is_file() and not p.name.startswith(".")),
        None,
    )


def load_json_dict(path: Path, label: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-RFC8259 constant: {c}")))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return None, f"{label} invalid JSON ({path.name}): {exc}"
    if not isinstance(obj, dict):
        return None, f"{label} must be a JSON object ({path.name})"
    return obj, None


def extract_contract_fields(contract: Any) -> list[str]:
    if isinstance(contract, list):
        return [str(x) for x in contract if isinstance(x, str)]
    if isinstance(contract, dict):
        fields = [str(x) for k in ("required_fields", "required", "fields") if isinstance(val := contract.get(k), list) for x in val if isinstance(x, str)]
        if not fields and isinstance(contract.get("properties"), dict):
            fields = [str(k) for k in contract["properties"].keys()]
        return fields
    return []


def validate(
    output_data: dict[str, Any], extracted_data: dict[str, Any] | None = None,
    input_data: dict[str, Any] | None = None, out_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(output_data, dict):
        return {"valid": False, "errors": ["result.json top-level must be a JSON object"], "warnings": []}

    try:
        json.dumps(output_data, allow_nan=False, ensure_ascii=False)
    except ValueError as exc:
        errors.append(f"Non-RFC-8259 JSON value (NaN/Infinity): {exc}")

    for key in REQUIRED_TOP_LEVEL:
        if key not in output_data:
            errors.append(f"Missing required top-level field: {key}")

    cid = output_data.get("case_id")
    if not isinstance(cid, str) or not cid.strip():
        errors.append("case_id must be a non-empty string")
    elif PLACEHOLDER_RE.search(cid):
        errors.append(f"Corrupt or placeholder case_id detected: {cid!r}")
    sr = output_data.get("status_reason")
    if not isinstance(sr, str) or not sr.strip():
        errors.append("status_reason must be a non-empty string")
    elif PLACEHOLDER_RE.search(sr):
        errors.append(f"Placeholder text detected in status_reason: {sr!r}")
    if not isinstance(output_data.get("uncertainties"), list):
        errors.append("uncertainties must be an array")

    ev = output_data.get("evidence")
    if isinstance(ev, dict):
        errors.extend(f"evidence missing required field: {ek}" for ek in ("source_file", "extractor_version", "candidate_index") if ek not in ev or ev[ek] in (None, ""))
    elif isinstance(ev, list):
        if not ev or not all(isinstance(x, dict) and x for x in ev):
            errors.append("evidence list must contain non-empty evidence objects")
    else:
        errors.append("evidence must be an object or non-empty array")

    if input_data:
        if (exp_case := input_data.get("case_id")) and cid != exp_case:
            errors.append(f"case_id mismatch: expected={exp_case}, actual={cid}")
        res_obj = output_data.get("result") if isinstance(output_data.get("result"), dict) else {}
        for cf in extract_contract_fields(input_data.get("output_contract")):
            if cf not in output_data and cf not in res_obj:
                errors.append(f"Missing output_contract required field: {cf}")

    status = output_data.get("status")
    if status not in VALID_STATUSES:
        errors.append(f"Invalid status: {status!r}")

    if out_dir and out_dir.is_dir():
        allowed = {"result.json"}
        if input_data and isinstance(oc := input_data.get("output_contract"), dict):
            for v in oc.values():
                if isinstance(v, dict) and isinstance(v.get("value"), str):
                    allowed.add(Path(v["value"]).name)
        for p in out_dir.iterdir():
            if p.is_file() and not p.name.startswith(".") and p.name not in allowed:
                errors.append(f"Unrequested sidecar in output directory: {p.name}")

    result = output_data.get("result")
    if not isinstance(result, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}
    candidates = result.get("candidates")
    if not isinstance(candidates, list):
        errors.append("result.candidates must be an array")
        return {"valid": False, "errors": errors, "warnings": warnings}

    corpus_norm, expected_ids, ext_by_id = "", [], {}
    if extracted_data:
        ext_by_id = {c["candidate_id"]: c for c in extracted_data.get("candidates", []) if isinstance(c, dict) and c.get("candidate_id")}
        expected_ids = list(ext_by_id.keys())
        all_texts = [b.get("text", "") for b in extracted_data.get("full_text_blocks", []) if isinstance(b, dict)]
        all_texts.extend(c.get("sentence_or_paragraph", "") for c in extracted_data.get("candidates", []) if isinstance(c, dict))
        corpus_norm = normalize_ws("\n".join(all_texts))

    seen_ids: list[str] = []
    revise_cnt = keep_cnt = 0
    for idx, item in enumerate(candidates):
        if not isinstance(item, dict):
            errors.append(f"candidates[{idx}] must be an object")
            continue
        item_cid = item.get("candidate_id") if isinstance(item.get("candidate_id"), str) and item["candidate_id"].strip() else f"idx-{idx}"
        if item_cid.startswith("idx-"):
            errors.append(f"candidates[{idx}] missing candidate_id")
        seen_ids.append(item_cid)

        for field in REQUIRED_CANDIDATE_FIELDS:
            if field not in item or item[field] in (None, ""):
                errors.append(f"{item_cid}: missing required field {field}")

        if (verdict := item.get("verdict")) not in VALID_VERDICTS:
            errors.append(f"{item_cid}: verdict must be '应修改' or '应保留', got {verdict!r}")
        elif verdict == "应修改":
            revise_cnt += 1
        else:
            keep_cnt += 1

        te = item.get("traceable_evidence")
        if not isinstance(te, dict):
            errors.append(f"{item_cid}: traceable_evidence must be an object")
        else:
            errors.extend(f"{item_cid}: traceable_evidence.{sub} cannot be empty" for sub in ("location", "quote", "context_link") if not isinstance(te.get(sub), str) or not str(te.get(sub)).strip())
            if isinstance(q := te.get("quote"), str) and q.strip() and corpus_norm and normalize_ws(q) not in corpus_norm:
                errors.append(f"{item_cid}: traceable_evidence.quote not found in manuscript: {q[:60]!r}")
            if (clink := str(te.get("context_link") or "")) and not ANCHOR_REF_RE.search(clink):
                errors.append(f"{item_cid}: traceable_evidence.context_link must cite a specific anchor (P#/T#/section)")

        obs_str, ctx_str, hd_str = str(item.get("observed_features") or ""), str(item.get("contextual_function") or ""), str(item.get("handling_direction") or "")
        for tk, val in (("handling_direction", hd_str), ("contextual_function", ctx_str), ("observed_features", obs_str)):
            if val and REWRITE_FORBIDDEN_RE.search(val): errors.append(f"{item_cid}: {tk} violates anti-rewrite rule by supplying replacement prose")
        if obs_str.strip() and normalize_ws(obs_str) == normalize_ws(ctx_str):
            errors.append(f"{item_cid}: observed_features and contextual_function must not be identical")

        bp = item.get("boundary_protection")
        if not isinstance(bp, dict):
            errors.append(f"{item_cid}: boundary_protection must be an object")
        elif verdict == "应修改":
            if not isinstance(bp.get("clean_only"), str) or not bp["clean_only"].strip(): errors.append(f"{item_cid}: clean_only required when verdict=='应修改'")
            if not isinstance(bp.get("must_preserve"), str) or not bp["must_preserve"].strip(): errors.append(f"{item_cid}: must_preserve required when verdict=='应修改'")
            elif GENERIC_BP_ONLY_RE.match(bp["must_preserve"].strip()): errors.append(f"{item_cid}: must_preserve is too generic; anchor concrete subject/bounds")
        elif verdict == "应保留":
            if not isinstance(bp.get("protected_function"), str) or not bp["protected_function"].strip(): errors.append(f"{item_cid}: protected_function required when verdict=='应保留'")
            elif GENERIC_BP_ONLY_RE.match(bp["protected_function"].strip()): errors.append(f"{item_cid}: protected_function is too generic; list concrete numbers/bounds")
            elif (src := ext_by_id.get(item_cid)) and src.get("cross_section_conflicts"): warnings.append(f"{item_cid}: kept despite extracted cross_section_conflicts; verify Gate 3")

    if len(seen_ids) != len(set(seen_ids)):
        errors.append(f"Duplicate candidate_id: {sorted({x for x in seen_ids if seen_ids.count(x) > 1})}")
    if extracted_data and status in SUCCESS_STATUSES and extracted_data.get("status") in SUCCESS_STATUSES:
        if missing := [x for x in expected_ids if x not in seen_ids]: errors.append(f"Missing candidate IDs: {missing}")
        if extra := [x for x in seen_ids if x not in expected_ids]: errors.append(f"Out-of-scope candidate IDs: {extra}")
    if isinstance(summary := result.get("summary"), dict):
        if summary.get("total_candidates") != len(candidates): warnings.append("summary.total_candidates mismatches len(candidates)")
        if summary.get("revise_count") != revise_cnt or summary.get("keep_count") != keep_cnt: warnings.append("summary counts mismatch per-candidate counts")
    return {"valid": len(errors) == 0, "case_id": cid, "checked_candidates": len(candidates), "revise_count": revise_cnt, "keep_count": keep_cnt, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ai-53cb5f80 result.json (v2.2)")
    parser.add_argument("--output"); parser.add_argument("--out-dir")
    parser.add_argument("--extracted", "--analysis-json", dest="extracted")
    parser.add_argument("--input-json", "--case-json", dest="input_json")
    args = parser.parse_args()

    out_path = Path(args.output) if args.output else (Path(args.out_dir) / "result.json" if args.out_dir else Path("/app/output/result.json"))
    out_dir = Path(args.out_dir) if args.out_dir else out_path.parent
    if not out_path.is_file():
        print(json.dumps({"valid": False, "errors": [f"Output file missing: {out_path}"]}, ensure_ascii=False, indent=2)); return 1
    output_data, out_err = load_json_dict(out_path, "output")
    if out_err or output_data is None:
        print(json.dumps({"valid": False, "errors": [out_err or "Invalid output JSON"]}, ensure_ascii=False, indent=2)); return 1
    extracted_data = None
    if args.extracted and Path(args.extracted).is_file():
        extracted_data, ext_err = load_json_dict(Path(args.extracted), "extracted")
        if ext_err:
            print(json.dumps({"valid": False, "errors": [ext_err]}, ensure_ascii=False, indent=2)); return 1
    input_data = None
    if in_json_path := discover_case_json(args.input_json):
        input_data, in_err = load_json_dict(in_json_path, "input_json")
        if in_err:
            print(json.dumps({"valid": False, "errors": [in_err]}, ensure_ascii=False, indent=2)); return 1
    report = validate(output_data, extracted_data, input_data, out_dir=out_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
