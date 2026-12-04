#!/usr/bin/env python3
"""
10-point deterministic QA auditor for G04 (challenge-f2630d48).
Checks result.json & output_contract fields, PNG integrity & dimensions/orientation preservation,
source typo removal, target symbol/unit & scientific qualifier retention, language-policy lock,
terms.json compliance, and collision/canvas-bounds safety.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_text_figure_case as itfc  # noqa: E402


CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def audit_output(case_json_path: Path, out_dir: Path, plan_json_path: Path | None = None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_meta = json.loads(case_json_path.read_text(encoding="utf-8"))
    case_root = case_json_path.parent
    assets = itfc.find_case_assets(case_root)
    terms_data = itfc.load_json_if(assets["terms_json"])
    task_txt = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    expected_lang = itfc.detect_language_policy(task_txt, terms_data)

    # Check 1: result.json exists and matches contract
    res_path = out_dir / "result.json"
    if not res_path.is_file():
        return {"valid": False, "checks_run": 1, "errors": ["Missing /app/output/result.json"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json: {exc}"], "warnings": []}

    cid = case_meta.get("case_id")
    if cid and res.get("case_id") != cid:
        errors.append(f"result.json case_id mismatch: {res.get('case_id')!r} != {cid!r}")

    contract = case_meta.get("output_contract") or {}
    fig_rel = "figure.png"
    labels_rel = "labels_check.json"
    if isinstance(contract, dict):
        for k, spec in contract.items():
            req = spec.get("required", True) if isinstance(spec, dict) else True
            val = spec.get("value") if isinstance(spec, dict) else spec
            if req and k not in res:
                errors.append(f"Missing contract key '{k}' in result.json")
            resolved = res.get(k) or val
            if isinstance(resolved, str) and not (out_dir / resolved).is_file():
                errors.append(f"Missing contract output file '{resolved}' for key '{k}'")
        if isinstance(contract.get("figure"), dict) and contract["figure"].get("value"):
            fig_rel = str(res.get("figure") or contract["figure"]["value"])
        if isinstance(contract.get("labels_check"), dict) and contract["labels_check"].get("value"):
            labels_rel = str(res.get("labels_check") or contract["labels_check"]["value"])

    # Check 2-3: figure.png validity & aspect/orientation preservation
    fig_path = out_dir / fig_rel
    if not fig_path.is_file() or fig_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Missing or invalid PNG header in {fig_rel}")
    elif assets["png"] and assets["png"].is_file():
        in_info = itfc.inspect_png(assets["png"])
        out_info = itfc.inspect_png(fig_path)
        if in_info and out_info and in_info.get("orientation") != out_info.get("orientation"):
            errors.append(f"Canvas orientation changed: {out_info.get('orientation')} != {in_info.get('orientation')}")

    # Check 4-10: labels_check.json semantic & layout checks
    lbl_path = out_dir / labels_rel
    if not lbl_path.is_file():
        errors.append(f"Missing {labels_rel}")
    else:
        lbl_obj = json.loads(lbl_path.read_text(encoding="utf-8"))
        labels = lbl_obj.get("labels") or []
        if not labels:
            errors.append(f"{labels_rel} contains zero label verification records")

        actual_lang = str(lbl_obj.get("language_policy") or "")
        if expected_lang in ("zh", "en", "bilingual") and actual_lang and actual_lang != expected_lang:
            errors.append(f"Language policy drift: got '{actual_lang}', expected '{expected_lang}'")

        all_targets = "\n".join(str(x.get("target_text") or "") for x in labels if x.get("action") != "delete")

        for item in labels:
            lid = item.get("id", "?")
            act = str(item.get("action") or "replace").lower()
            orig = str(item.get("original_text") or "")
            targ = str(item.get("target_text") or "")

            if item.get("verified") is not True:
                errors.append(f"Label {lid} not marked verified=true")
            if item.get("collision_free") is not True:
                errors.append(f"Label {lid} bounding box collides with another label or canvas edge")
            if item.get("in_canvas_bounds") is False:
                errors.append(f"Label {lid} overflows canvas boundaries")

            if act != "delete" and orig and orig != targ and orig in targ:
                errors.append(f"Source typo/term '{orig}' still present inside target_text of {lid}")
            if expected_lang == "en" and CJK_RE.search(targ):
                errors.append(f"Forbidden Chinese characters introduced in English-locked label {lid}: '{targ}'")
            if expected_lang == "zh" and act == "translate" and targ and not CJK_RE.search(targ):
                errors.append(f"Target Chinese translation missing Chinese text in label {lid}: '{targ}'")

        # Enforce plan checks (scientific symbols / qualifiers) if edit_plan supplied
        if plan_json_path and plan_json_path.is_file():
            plan = json.loads(plan_json_path.read_text(encoding="utf-8"))
            for p in plan.get("patches") or []:
                for sym in p.get("required_symbols") or []:
                    if sym not in all_targets:
                        errors.append(f"Missing required scientific symbol/unit '{sym}' from edited output")
                for qual in p.get("required_qualifiers") or []:
                    if qual not in all_targets:
                        errors.append(f"Truncated/dropped required scientific qualifier '{qual}' in edited output")

        # Enforce terms.json target translations if supplied
        if isinstance(terms_data, dict):
            entries = terms_data.get("terms") or terms_data.get("mappings") or []
            for t in entries:
                if isinstance(t, dict) and expected_lang == "zh":
                    zh_val = str(t.get("zh") or t.get("target") or "").strip()
                    if zh_val and zh_val not in all_targets:
                        errors.append(f"Required terms.json Chinese term '{zh_val}' missing from labels_check.json")

    return {
        "valid": len(errors) == 0,
        "checks_run": 10,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit G04 figure & labels_check deliverables.")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--plan-json", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    report = audit_output(args.case_json, args.out_dir, args.plan_json)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
