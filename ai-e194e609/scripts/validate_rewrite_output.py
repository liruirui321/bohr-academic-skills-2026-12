#!/usr/bin/env python3
"""
Zero-dependency non-deadlocking fidelity & contract validator for ai-e194e609 result.json (v2.0.0).

Checks symmetric outer keys, placeholder/corrupt ID rejection, 1-to-1 target coverage,
numeric/unit preservation, citation conservation, [LOCKED] span conservation, epistemic
status guard, language consistency, limitation qualifier preservation, drop-in cleanliness,
AI-tell residue, fidelity_checklist completeness, and clean output directory hygiene.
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
VALID_ACTIONS = {"保真改写", "原样保留"}
VALID_CHECK_STATUSES = {"通过", "需作者复核"}
REQUIRED_ITEM_FIELDS = ("target_id", "action", "language", "original_excerpt", "replacement_text", "issues_addressed", "fidelity_checklist")
REQUIRED_CHECKLIST_FIELDS = ("facts_and_numbers", "research_status", "citations_and_attribution", "scope_and_negation", "claim_strength", "pending_review_items", "check_status")

NON_DROPIN_PREFIX_RE = re.compile(
    r"^(?:改写稿\s*[:：]|替换稿\s*[:：]|建议改为\s*[:：]|修改后文本\s*[:：]|[\[\(【]?\s*E\d{2}\s*[\]\)】]?\s*[:：｜]|```)",
    re.IGNORECASE,
)
STUBBORN_AI_TELL_RE = re.compile(
    r"(不仅[^。；\n]{1,35}更(?:是|在于)|显而易见|总而言之|不言而喻|里程碑式|"
    r"不容忽视|至关重要|具有重要(?:的)?(?:工程|学术|理论|实践)?意义|不可或缺|"
    r"从本质上看|客观而言|值得注意的|再次印证|填补了[^。；\n]{0,20}空白|"
    r"delve\s+into|it\s+is\s+worth\s+noting\s+that|testament\s+to|pivotal\s+role|"
    r"sheds\s+indispensable\s+light|\bunequivocally\b|\buniversally\b|\bcrucially\b)",
    re.IGNORECASE,
)
COMPLETED_OVERRIDE_RE = re.compile(
    r"(已完成验证|已全面证实|已经彻底解决|has\s+been\s+fully\s+validated|empirically\s+confirmed\s+in\s+practice|observed\s+in\s+real\s+classroom\s+recordings)",
    re.IGNORECASE,
)
PENDING_WORDS = (
    "拟", "待", "计划", "未开展", "尚未", "概念方案", "构造示例", "自述", "初步", "探索",
    "proposed", "planned", "pending", "to be", "not yet", "constructed", "illustrative",
    "self-reported", "perceived", "hypothetical", "preliminary", "exploratory", "tentative",
)
LIMITATION_QUALIFIERS = (
    ("indiscriminately", ("indiscriminately", "without qualification", "uniformly", "broadly")),
    ("necessarily", ("necessarily", "in all cases", "automatically")),
    ("directly", ("directly", "immediately", "as written")),
    ("随意", ("随意", "笼统", "一概", "直接")),
    ("必然", ("必然", "必定", "必然地")),
)
NEGATION_CUES_RE = re.compile(r"\b(?:cannot|can't|not|never|unable\s+to)\b|(?:不可|不能|并非|并不|无法)", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"(?:__CORRUPT|\bTODO\b|\bTBD\b|placeholder)", re.IGNORECASE)


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _has_visible_files(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError:
        return False


def discover_case_json(explicit: str | None = None) -> Path | None:
    if explicit and Path(explicit).is_file():
        return Path(explicit).resolve()
    for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")):
        if _has_visible_files(d):
            for name in ("case.json", "input.json"):
                if (p := d / name).is_file():
                    return p.resolve()
    return None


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
        for ek in ("source_file", "extractor_version", "target_index"):
            if ek not in ev or ev[ek] in (None, ""):
                errors.append(f"evidence missing required field: {ek}")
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
    rewrites = result.get("rewrites")
    if not isinstance(rewrites, list):
        errors.append("result.rewrites must be an array")
        return {"valid": False, "errors": errors, "warnings": warnings}

    extracted_by_id = {t["target_id"]: t for t in (extracted_data or {}).get("targets", []) if isinstance(t, dict) and t.get("target_id")}
    seen_ids: list[str] = []
    rewritten_cnt = kept_cnt = 0

    for idx, item in enumerate(rewrites):
        if not isinstance(item, dict):
            errors.append(f"rewrites[{idx}] must be an object")
            continue
        tid = item.get("target_id") if isinstance(item.get("target_id"), str) and item["target_id"].strip() else f"idx-{idx}"
        if tid.startswith("idx-"):
            errors.append(f"rewrites[{idx}] missing target_id")
        seen_ids.append(tid)

        for field in REQUIRED_ITEM_FIELDS:
            if field not in item or item[field] in (None, ""):
                errors.append(f"{tid}: missing required field {field}")

        if (action := item.get("action")) not in VALID_ACTIONS:
            errors.append(f"{tid}: invalid action {action!r}")
        elif action == "保真改写":
            rewritten_cnt += 1
        else:
            kept_cnt += 1

        rep = str(item.get("replacement_text") or "").strip()
        orig = str(item.get("original_excerpt") or "").strip()
        if rep and NON_DROPIN_PREFIX_RE.match(rep):
            errors.append(f"{tid}: replacement_text contains non-drop-in prefix")
        if action == "保真改写" and rep and STUBBORN_AI_TELL_RE.search(rep):
            errors.append(f"{tid}: replacement_text retains AI-tell residue")

        if src := extracted_by_id.get(tid):
            fa = src.get("fact_anchors") or {}
            for num_token in fa.get("numbers_and_units", []):
                if (m_num := re.search(r"\d+(?:\.\d+)?", num_token)) and m_num.group(0) not in rep:
                    errors.append(f"{tid}: dropped number/threshold '{m_num.group(0)}' (from '{num_token}')")
            rep_norm = normalize_ws(rep)
            for cite in fa.get("citations", []):
                if normalize_ws(cite) not in rep_norm:
                    errors.append(f"{tid}: dropped or altered citation '{cite}'")
            for lspan in fa.get("locked_spans", []):
                if lspan and normalize_ws(lspan) not in rep_norm:
                    errors.append(f"{tid}: altered [LOCKED] span '{lspan[:40]}'")
            if (ep_markers := fa.get("epistemic_status_markers", [])) and rep:
                if COMPLETED_OVERRIDE_RE.search(rep):
                    errors.append(f"{tid}: escalated pending/proposed/example status to completed")
                if not any(pw.lower() in rep.lower() for pw in (*PENDING_WORDS, *ep_markers)):
                    errors.append(f"{tid}: missing epistemic status marker matching {ep_markers}")
            if fa.get("detected_language", "zh") == "en" and rep:
                cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", rep))
                if cjk_chars / max(1, len(rep)) > 0.05:
                    errors.append(f"{tid}: English target translated into Chinese ({cjk_chars} CJK chars)")
            orig_para = str(src.get("original_paragraph") or orig or "")
            if orig_para and rep and NEGATION_CUES_RE.search(orig_para) and NEGATION_CUES_RE.search(rep):
                orig_low, rep_low = orig_para.lower(), rep.lower()
                for marker, forms in LIMITATION_QUALIFIERS:
                    pat = rf"(?<![a-z]){re.escape(marker)}(?![a-z])" if marker.isascii() else re.escape(marker)
                    if re.search(pat, orig_low) and not any(
                        (re.search(rf"(?<![a-z]){re.escape(f)}(?![a-z])", rep_low) if f.isascii() else f in rep_low) for f in forms
                    ):
                        errors.append(f"{tid}: dropped limitation qualifier '{marker}' while keeping negation")
            if orig and normalize_ws(orig) not in normalize_ws(src.get("original_paragraph", "")):
                warnings.append(f"{tid}: original_excerpt differs from extracted paragraph")

        fc = item.get("fidelity_checklist")
        if not isinstance(fc, dict):
            errors.append(f"{tid}: fidelity_checklist must be an object")
        else:
            for ckey in REQUIRED_CHECKLIST_FIELDS:
                if ckey not in fc:
                    errors.append(f"{tid}: fidelity_checklist missing {ckey}")
                elif ckey == "pending_review_items" and not isinstance(fc[ckey], list):
                    errors.append(f"{tid}: pending_review_items must be an array")
                elif ckey == "check_status" and fc[ckey] not in VALID_CHECK_STATUSES:
                    errors.append(f"{tid}: invalid check_status {fc[ckey]!r}")
                elif ckey not in ("pending_review_items", "check_status") and (not isinstance(fc[ckey], str) or not fc[ckey].strip()):
                    errors.append(f"{tid}: fidelity_checklist.{ckey} cannot be empty")

    if len(seen_ids) != len(set(seen_ids)):
        errors.append(f"Duplicate target_id: {sorted({x for x in seen_ids if seen_ids.count(x) > 1})}")
    if extracted_data and status in SUCCESS_STATUSES and extracted_data.get("status") in SUCCESS_STATUSES:
        expected_ids = list(extracted_by_id.keys())
        if missing := [x for x in expected_ids if x not in seen_ids]:
            errors.append(f"Missing target_ids: {missing}")
        if extra := [x for x in seen_ids if x not in expected_ids]:
            errors.append(f"Out-of-scope target_ids: {extra}")
    if isinstance(summary := result.get("summary"), dict):
        if summary.get("total_targets") != len(rewrites):
            warnings.append("summary.total_targets mismatches len(rewrites)")
        if summary.get("rewritten_count") != rewritten_cnt or summary.get("kept_count") != kept_cnt:
            warnings.append("summary counts mismatch per-target counts")

    return {
        "valid": len(errors) == 0, "case_id": cid, "checked_targets": len(rewrites),
        "rewritten_count": rewritten_cnt, "kept_count": kept_cnt, "errors": errors, "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ai-e194e609 result.json (v2.0)")
    parser.add_argument("--output", help="Path to result.json")
    parser.add_argument("--out-dir", help="Output directory containing result.json")
    parser.add_argument("--extracted", "--analysis-json", dest="extracted", help="Path to extracted_targets.json")
    parser.add_argument("--input-json", "--case-json", dest="input_json", help="Path to case.json / input.json")
    args = parser.parse_args()

    out_path = Path(args.output) if args.output else (Path(args.out_dir) / "result.json" if args.out_dir else Path("/app/output/result.json"))
    out_dir = Path(args.out_dir) if args.out_dir else out_path.parent
    if not out_path.is_file():
        print(json.dumps({"valid": False, "errors": [f"Output file missing: {out_path}"]}, ensure_ascii=False, indent=2))
        return 1

    output_data = json.loads(out_path.read_text(encoding="utf-8"))
    extracted_data = json.loads(Path(args.extracted).read_text(encoding="utf-8")) if args.extracted and Path(args.extracted).is_file() else None
    in_json_path = discover_case_json(args.input_json)
    input_data = json.loads(in_json_path.read_text(encoding="utf-8-sig")) if in_json_path else None

    report = validate(output_data, extracted_data, input_data, out_dir=out_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
