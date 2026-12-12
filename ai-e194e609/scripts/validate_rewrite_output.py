#!/usr/bin/env python3
"""
Zero-dependency non-deadlocking factual-anchor diff & fidelity validator for ai-e194e609 (v2.2.0).

Checks symmetric outer keys, RFC-8259 JSON (no NaN/Infinity), corrupt/non-dict JSON guards,
1-to-1 target coverage, exact factual-anchor diff (numbers, units, statistical tests, technical
codes, citations, [LOCKED] spans, zero accidental entity/quantity drift), epistemic status guard,
observational de-causalization, hedge/negation conservation, AI-tell residue, and clean output dir.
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

from extract_rewrite_targets import UNIT_PAT, compute_fact_anchors, compute_factual_anchor_diff  # noqa: E402

REQUIRED_TOP_LEVEL = ("case_id", "status", "status_reason", "result", "evidence", "uncertainties")
VALID_STATUSES = {"success", "partial", "cannot_determine", "failed", "成功", "部分完成", "无法判断", "失败"}
SUCCESS_STATUSES = {"success", "成功"}
VALID_ACTIONS = {"保真改写", "原样保留"}
VALID_CHECK_STATUSES = {"通过", "需作者复核"}
REQUIRED_ITEM_FIELDS = ("target_id", "action", "language", "original_excerpt", "replacement_text", "issues_addressed", "fidelity_checklist")
REQUIRED_CHECKLIST_FIELDS = ("facts_and_numbers", "research_status", "citations_and_attribution", "scope_and_negation", "claim_strength", "pending_review_items", "check_status")

NON_DROPIN_PREFIX_RE = re.compile(r"^(?:改写稿\s*[:：]|替换稿\s*[:：]|建议改为\s*[:：]|修改后文本\s*[:：]|[\[\(【]?\s*E\d{2}\s*[\]\)】]?\s*[:：｜]|```)", re.IGNORECASE)
STUBBORN_AI_TELL_RE = re.compile(
    r"(不仅[^。；\n]{1,35}更(?:是|在于)|显而易见|总而言之|不言而喻|里程碑式|不容忽视|至关重要|"
    r"具有重要(?:的)?(?:工程|学术|理论|实践)?意义|不可或缺|从本质上看|客观而言|值得注意的|再次印证|"
    r"填补了[^。；\n]{0,20}空白|delve\s+into|it\s+is\s+worth\s+noting\s+that|testament\s+to|pivotal\s+role|"
    r"sheds\s+indispensable\s+light|\bunequivocally\b|\buniversally\b|\bcrucially\b)",
    re.IGNORECASE,
)
COMPLETED_OVERRIDE_RE = re.compile(r"(已完成验证|已全面证实|已经彻底解决|has\s+been\s+fully\s+validated|empirically\s+confirmed\s+in\s+practice|observed\s+in\s+real\s+classroom\s+recordings)", re.IGNORECASE)
OBS_CAUSAL_LEAP_RE = re.compile(r"(?:共同驱动|直接导致|决定了[^。；\n]{0,15}分化|证明了[^。；\n]{0,15}因果|proves\s+that\s+[^.]*\bcaus)", re.IGNORECASE)
FLAT_NEGATION_FLIP_RE = re.compile(r"\b(?:does\s+not\s+show|failed\s+to\s+show|no\s+evidence\s+at\s+all)\b", re.IGNORECASE)
PENDING_WORDS = ("拟", "待", "计划", "未开展", "尚未", "概念方案", "构造示例", "自述", "初步", "探索", "proposed", "planned", "pending", "to be", "not yet", "constructed", "illustrative", "self-reported", "perceived", "hypothetical", "preliminary", "exploratory", "tentative")
LIMITATION_QUALIFIERS = (("indiscriminately", ("indiscriminately", "without qualification", "uniformly", "broadly")), ("necessarily", ("necessarily", "in all cases", "automatically")), ("directly", ("directly", "immediately", "as written")), ("随意", ("随意", "笼统", "一概", "直接")), ("必然", ("必然", "必定", "必然地")))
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
    return next((p.resolve() for d in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if _has_visible_files(d) for n in ("case.json", "input.json") if (p := d / n).is_file() and not p.name.startswith(".")), None)


def load_json_dict(path: Path, label: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Non-RFC8259 constant: {c}")))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return None, f"{label} invalid JSON ({path.name}): {exc}"
    return (obj, None) if isinstance(obj, dict) else (None, f"{label} must be a JSON object ({path.name})")


def extract_contract_fields(contract: Any) -> list[str]:
    if isinstance(contract, list):
        return [str(x) for x in contract if isinstance(x, str)]
    if isinstance(contract, dict):
        fields = [str(x) for k in ("required_fields", "required", "fields") if isinstance(val := contract.get(k), list) for x in val if isinstance(x, str)]
        return fields or ([str(k) for k in contract["properties"].keys()] if isinstance(contract.get("properties"), dict) else [])
    return []


def validate(output_data: dict[str, Any], extracted_data: dict[str, Any] | None = None, input_data: dict[str, Any] | None = None, out_dir: Path | None = None) -> dict[str, Any]:
    errors, warnings = [], []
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
    if not isinstance(cid, str) or not cid.strip(): errors.append("case_id must be a non-empty string")
    elif PLACEHOLDER_RE.search(cid): errors.append(f"Corrupt or placeholder case_id detected: {cid!r}")
    sr = output_data.get("status_reason")
    if not isinstance(sr, str) or not sr.strip(): errors.append("status_reason must be a non-empty string")
    elif PLACEHOLDER_RE.search(sr): errors.append(f"Placeholder text detected in status_reason: {sr!r}")
    if not isinstance(output_data.get("uncertainties"), list):
        errors.append("uncertainties must be an array")

    ev = output_data.get("evidence")
    if isinstance(ev, dict):
        errors.extend(f"evidence missing required field: {ek}" for ek in ("source_file", "extractor_version", "target_index") if ek not in ev or ev[ek] in (None, ""))
    elif isinstance(ev, list):
        if not ev or not all(isinstance(x, dict) and x for x in ev): errors.append("evidence list must contain non-empty evidence objects")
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
            allowed.update(Path(v["value"]).name for v in oc.values() if isinstance(v, dict) and isinstance(v.get("value"), str))
        errors.extend(f"Unrequested sidecar in output directory: {p.name}" for p in out_dir.iterdir() if p.is_file() and not p.name.startswith(".") and p.name not in allowed)

    result = output_data.get("result")
    if not isinstance(result, dict):
        return {"valid": False, "errors": errors + ["result must be an object"], "warnings": warnings}
    rewrites = result.get("rewrites")
    if not isinstance(rewrites, list):
        return {"valid": False, "errors": errors + ["result.rewrites must be an array"], "warnings": warnings}

    extracted_by_id = {t["target_id"]: t for t in (extracted_data or {}).get("targets", []) if isinstance(t, dict) and t.get("target_id")}
    obs_ctx = bool((extracted_data or {}).get("observational_context", {}).get("detected"))
    seen_ids, rewritten_cnt, kept_cnt, audit_ledger = [], 0, 0, []

    for idx, item in enumerate(rewrites):
        if not isinstance(item, dict):
            errors.append(f"rewrites[{idx}] must be an object"); continue
        tid = item.get("target_id") if isinstance(item.get("target_id"), str) and item["target_id"].strip() else f"idx-{idx}"
        if tid.startswith("idx-"): errors.append(f"rewrites[{idx}] missing target_id")
        seen_ids.append(tid)
        errors.extend(f"{tid}: missing required field {f}" for f in REQUIRED_ITEM_FIELDS if f not in item or item[f] in (None, ""))

        if (action := item.get("action")) not in VALID_ACTIONS: errors.append(f"{tid}: invalid action {action!r}")
        elif action == "保真改写": rewritten_cnt += 1
        else: kept_cnt += 1

        rep, orig = str(item.get("replacement_text") or "").strip(), str(item.get("original_excerpt") or "").strip()
        if rep and NON_DROPIN_PREFIX_RE.match(rep): errors.append(f"{tid}: replacement_text contains non-drop-in prefix")
        if action == "保真改写" and rep and STUBBORN_AI_TELL_RE.search(rep): errors.append(f"{tid}: replacement_text retains AI-tell residue")

        src = extracted_by_id.get(tid)
        fa = (src.get("fact_anchors") if src else None) or (compute_fact_anchors(orig, tid) if orig else None)
        orig_para = str((src or {}).get("original_paragraph") or orig or "")
        if fa and rep:
            diff = compute_factual_anchor_diff(orig_para, rep, fa)
            audit_ledger.append({"target_id": tid, **diff})
            for dnum in diff["dropped_numbers"]: errors.append(f"{tid}: dropped number/threshold '{dnum}'")
            for udrift in diff["unit_or_quantity_drift"]: errors.append(f"{tid}: unit/quantity drift for '{udrift}'")
            for dstat in diff["dropped_statistical_tests"]: errors.append(f"{tid}: dropped or altered statistical test '{dstat}'")
            for dcode in diff["dropped_technical_codes"]: errors.append(f"{tid}: dropped or altered technical code '{dcode}'")
            for dcite in diff["dropped_citations"]: errors.append(f"{tid}: dropped or altered citation '{dcite}'")
            for dlock in diff["dropped_locked_spans"]: errors.append(f"{tid}: altered [LOCKED] span '{dlock[:40]}'")
            if action == "保真改写" and diff["added_ungrounded_numbers"]:
                errors.append(f"{tid}: accidental ungrounded number(s) introduced: {diff['added_ungrounded_numbers']}")
            if ep_markers := fa.get("epistemic_status_markers", []):
                if COMPLETED_OVERRIDE_RE.search(rep): errors.append(f"{tid}: escalated pending/proposed/example status to completed")
                if not any(pw.lower() in rep.lower() for pw in (*PENDING_WORDS, *ep_markers)): errors.append(f"{tid}: missing epistemic status marker matching {ep_markers}")
            if fa.get("detected_language", "zh") == "en":
                cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", rep))
                if cjk_chars / max(1, len(rep)) > 0.05: errors.append(f"{tid}: English target translated into Chinese ({cjk_chars} CJK chars)")
            if obs_ctx and action == "保真改写" and OBS_CAUSAL_LEAP_RE.search(rep) and not OBS_CAUSAL_LEAP_RE.search(orig_para):
                errors.append(f"{tid}: escalated observational framing into causal verb under observational_context")
            if orig_para and not NEGATION_CUES_RE.search(orig_para) and FLAT_NEGATION_FLIP_RE.search(rep):
                errors.append(f"{tid}: flipped positive/hedged claim into flat negation")
            if orig_para and NEGATION_CUES_RE.search(orig_para) and NEGATION_CUES_RE.search(rep):
                orig_low, rep_low = orig_para.lower(), rep.lower()
                for marker, forms in LIMITATION_QUALIFIERS:
                    pat = rf"(?<![a-z]){re.escape(marker)}(?![a-z])" if marker.isascii() else re.escape(marker)
                    if re.search(pat, orig_low) and not any((re.search(rf"(?<![a-z]){re.escape(f)}(?![a-z])", rep_low) if f.isascii() else f in rep_low) for f in forms):
                        errors.append(f"{tid}: dropped limitation qualifier '{marker}' while keeping negation")
        if src and orig and normalize_ws(orig) not in normalize_ws(src.get("original_paragraph", "")):
            warnings.append(f"{tid}: original_excerpt differs from extracted paragraph")

        fc = item.get("fidelity_checklist")
        if not isinstance(fc, dict):
            errors.append(f"{tid}: fidelity_checklist must be an object")
        else:
            for ckey in REQUIRED_CHECKLIST_FIELDS:
                if ckey not in fc: errors.append(f"{tid}: fidelity_checklist missing {ckey}")
                elif ckey == "pending_review_items" and not isinstance(fc[ckey], list): errors.append(f"{tid}: pending_review_items must be an array")
                elif ckey == "check_status" and fc[ckey] not in VALID_CHECK_STATUSES: errors.append(f"{tid}: invalid check_status {fc[ckey]!r}")
                elif ckey not in ("pending_review_items", "check_status") and (not isinstance(fc[ckey], str) or not fc[ckey].strip()): errors.append(f"{tid}: fidelity_checklist.{ckey} cannot be empty")

    if len(seen_ids) != len(set(seen_ids)):
        errors.append(f"Duplicate target_id: {sorted({x for x in seen_ids if seen_ids.count(x) > 1})}")
    if extracted_data and status in SUCCESS_STATUSES and extracted_data.get("status") in SUCCESS_STATUSES:
        expected_ids = list(extracted_by_id.keys())
        if missing := [x for x in expected_ids if x not in seen_ids]: errors.append(f"Missing target_ids: {missing}")
        if extra := [x for x in seen_ids if x not in expected_ids]: errors.append(f"Out-of-scope target_ids: {extra}")
    if isinstance(summary := result.get("summary"), dict):
        if summary.get("total_targets") != len(rewrites): warnings.append("summary.total_targets mismatches len(rewrites)")
        if summary.get("rewritten_count") != rewritten_cnt or summary.get("keep_count") != kept_cnt: warnings.append("summary counts mismatch per-target counts")

    return {"valid": len(errors) == 0, "case_id": cid, "checked_targets": len(rewrites), "rewritten_count": rewritten_cnt, "kept_count": kept_cnt, "factual_anchor_audit_ledger": audit_ledger, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ai-e194e609 result.json (v2.2)")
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
        if ext_err: print(json.dumps({"valid": False, "errors": [ext_err]}, ensure_ascii=False, indent=2)); return 1
    input_data = None
    if in_json_path := discover_case_json(args.input_json):
        input_data, in_err = load_json_dict(in_json_path, "input_json")
        if in_err: print(json.dumps({"valid": False, "errors": [in_err]}, ensure_ascii=False, indent=2)); return 1
    report = validate(output_data, extracted_data, input_data, out_dir=out_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
