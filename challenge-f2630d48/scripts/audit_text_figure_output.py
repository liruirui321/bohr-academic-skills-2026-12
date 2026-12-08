#!/usr/bin/env python3
"""
10-point deterministic QA auditor for G04 (challenge-f2630d48).
Auto-discovers inputs & out_dir, enforces symmetric result.json, zero unrequested sidecars,
PNG integrity & orientation/dimension match, bit-exact non-target pixel invariance, typo removal,
scientific symbol/qualifier retention, strict language-version lock (en/zh/bilingual),
terms.json compliance, and pairwise bbox collision/canvas-bounds checks.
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
import apply_text_and_bilingual_layout as atbl  # noqa: E402
import inspect_text_figure_case as itfc  # noqa: E402

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
ALLOWED_STATUS = {"completed", "success", "partial", "blocked", "cannot_determine", "failed"}
REQUIRED_TOP_KEYS = {
    "case_id", "status", "status_reason", "language_policy", "figure",
    "labels_check", "audit", "result", "evidence", "uncertainties",
}


def audit_output(
    case_json_path: Path | None = None, out_dir: Path | None = None,
    plan_json_path: Path | None = None, input_dir: Path | None = None,
) -> dict[str, Any]:
    from PIL import Image  # type: ignore

    errors: list[str] = []
    warnings: list[str] = []

    info = itfc.inspect_case(case_json_path, input_dir)
    case_root = Path(info["input_dir"])
    case_meta = itfc.load_case_meta(Path(info["case_json"]) if info.get("case_json") else None, case_root)
    assets = itfc.find_case_assets(case_root)
    terms_data = itfc.load_json_if(assets["terms_json"])
    font_rules = itfc.load_json_if(assets["font_rules"]) or {}
    task_txt = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    expected_lang = itfc.detect_language_policy(task_txt, terms_data, case_meta, font_rules)
    resolved_out = (out_dir or (Path("/app/output") if Path("/app").exists() else Path("output"))).resolve()

    # Check 1: result.json existence, case_id, placeholders & symmetric schema
    res_path = resolved_out / "result.json"
    if not res_path.is_file():
        return {"valid": False, "checks_run": 1, "errors": [f"Missing {res_path}"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json: {exc}"], "warnings": []}
    if not isinstance(res, dict):
        return {"valid": False, "checks_run": 2, "errors": ["result.json must be a JSON object"], "warnings": []}

    if (cid := case_meta.get("case_id")) and res.get("case_id") != cid:
        errors.append(f"result.json case_id mismatch: {res.get('case_id')!r} != {cid!r}")
    if res.get("status") not in ALLOWED_STATUS:
        errors.append(f"Invalid status in result.json: {res.get('status')!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("result.json status_reason must be a non-empty string")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("result.json contains forbidden placeholder text")
    for bad_key in ("result.json", "result_json"):
        if bad_key in res:
            errors.append(f"Forbidden path-spec key '{bad_key}' copied into result.json")
    if missing_top := sorted(REQUIRED_TOP_KEYS - set(res.keys())):
        errors.append(f"Asymmetric result.json missing top-level keys: {missing_top}")

    # Check 2: output_contract files & zero unrequested sidecars
    contract = case_meta.get("output_contract") or {}
    fig_rel, labels_rel = "figure.png", "labels_check.json"
    allowed_files = {"result.json", fig_rel, labels_rel}
    if isinstance(contract, dict):
        for k, spec in contract.items():
            req = spec.get("required", True) if isinstance(spec, dict) else True
            val = spec.get("value") if isinstance(spec, dict) else spec
            if isinstance(spec, dict) and isinstance(res.get(k), dict):
                errors.append(f"output_contract spec dict '{k}' copied verbatim into result.json")
            if req and k not in res:
                errors.append(f"Missing contract key '{k}' in result.json")
            if isinstance(resolved := (res.get(k) if isinstance(res.get(k), str) else val), str):
                allowed_files.add(resolved)
                if not (fp := resolved_out / resolved).is_file() or fp.stat().st_size == 0:
                    errors.append(f"Missing or empty contract output file '{resolved}' for key '{k}'")
        fig_rel = str(res.get("figure") or (contract.get("figure") or {}).get("value") or fig_rel)
        labels_rel = str(res.get("labels_check") or (contract.get("labels_check") or {}).get("value") or labels_rel)

    if sidecars := sorted(p.name for p in resolved_out.iterdir() if p.is_file() and not p.name.startswith(".") and p.name not in allowed_files):
        errors.append(f"Unrequested sidecar file(s) in {resolved_out.name}: {sidecars}")

    # Check 3: figure.png validity, orientation & dimensions
    fig_path = resolved_out / fig_rel
    in_w, in_h = 0, 0
    if not fig_path.is_file() or fig_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Missing or invalid PNG header in {fig_rel}")
    elif assets["png"] and assets["png"].is_file():
        in_info, out_info = itfc.inspect_png(assets["png"]), itfc.inspect_png(fig_path)
        if in_info and out_info:
            in_w, in_h = int(in_info.get("width") or 0), int(in_info.get("height") or 0)
            if in_info.get("orientation") != out_info.get("orientation"):
                errors.append(f"Canvas orientation changed: {out_info.get('orientation')} != {in_info.get('orientation')}")
            if (in_w, in_h) != (out_info.get("width"), out_info.get("height")):
                errors.append(f"Canvas dimensions changed: {(out_info.get('width'), out_info.get('height'))} != {(in_w, in_h)}")

    # Check 4-10: labels_check.json semantics, pixel invariance, symbols, language lock & collisions
    lbl_path = resolved_out / labels_rel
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

        # Direct non-target pixel invariance verification on raster PNG
        patch_boxes = [item.get("bbox") for item in labels if isinstance(item, dict) and isinstance(item.get("bbox"), list) and len(item.get("bbox")) == 4]
        if patch_boxes and assets["png"] and assets["png"].is_file() and fig_path.is_file() and fig_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
            with Image.open(assets["png"]) as bim, Image.open(fig_path) as fim:
                if bim.size == fim.size and (drift := atbl.compute_outside_changed(bim, fim, patch_boxes)) > 0:
                    errors.append(f"Non-target pixels modified outside patch bboxes: {drift} pixels drifted")

        all_targets = "\n".join(str(x.get("target_text") or "") for x in labels if x.get("action") != "delete")
        for idx, item in enumerate(labels):
            lid = item.get("id", f"L{idx+1}")
            act = str(item.get("action") or "replace").lower()
            orig, targ = str(item.get("original_text") or ""), str(item.get("target_text") or "")

            if item.get("verified") is not True:
                errors.append(f"Label {lid} not marked verified=true")
            if item.get("collision_free") is not True:
                errors.append(f"Label {lid} bounding box collides with another label or overflows")
            if item.get("in_canvas_bounds") is False:
                errors.append(f"Label {lid} overflows canvas boundaries")
            if item.get("fits_bbox") is False:
                errors.append(f"Label {lid} text overflows its bbox")
            if isinstance(b1 := item.get("bbox"), list) and len(b1) == 4 and in_w > 0:
                if not (0 <= b1[0] < b1[2] <= in_w and 0 <= b1[1] < b1[3] <= in_h):
                    errors.append(f"Label {lid} bbox {b1} exceeds canvas {(in_w, in_h)}")
                for j in range(idx + 1, len(labels)):
                    if isinstance(b2 := labels[j].get("bbox"), list) and len(b2) == 4:
                        if b1[0] < b2[2] and b1[2] > b2[0] and b1[1] < b2[3] and b1[3] > b2[1]:
                            errors.append(f"Label {lid} bbox {b1} overlaps {labels[j].get('id', '?')} bbox {b2}")

            if act != "delete" and orig and orig != targ and orig in targ and expected_lang != "bilingual":
                errors.append(f"Source typo/term '{orig}' still present inside target_text of {lid}")
            if expected_lang == "en" and CJK_RE.search(targ):
                errors.append(f"Forbidden Chinese characters introduced in English-locked label {lid}: '{targ}'")
            if expected_lang == "zh" and act == "translate" and targ and not CJK_RE.search(targ):
                errors.append(f"Target Chinese translation missing Chinese text in label {lid}: '{targ}'")
            if expected_lang == "bilingual" and act != "delete" and targ and not (CJK_RE.search(targ) and LATIN_RE.search(targ)):
                errors.append(f"Bilingual label {lid} missing either Chinese or English component: '{targ}'")

        plan_p = plan_json_path or next((p for p in (resolved_out.parent / "work" / "edit_plan.json", Path("/app/work/edit_plan.json")) if p.is_file()), None)
        if plan_p and plan_p.is_file():
            plan = json.loads(plan_p.read_text(encoding="utf-8"))
            for p in plan.get("patches") or []:
                for sym in p.get("required_symbols") or []:
                    if sym not in all_targets:
                        errors.append(f"Missing required scientific symbol/unit '{sym}' from edited output")
                for qual in p.get("required_qualifiers") or []:
                    if qual not in all_targets:
                        errors.append(f"Truncated/dropped required scientific qualifier '{qual}' in edited output")

        if isinstance(terms_data, dict):
            for t in (terms_data.get("terms") or terms_data.get("mappings") or []):
                if isinstance(t, dict):
                    zh_val = str(t.get("zh") or t.get("target") or "").strip()
                    en_val = str(t.get("en") or t.get("source") or "").strip()
                    if expected_lang in ("zh", "bilingual") and zh_val and zh_val not in all_targets:
                        errors.append(f"Required terms.json Chinese term '{zh_val}' missing from labels_check.json")
                    if expected_lang == "bilingual" and en_val and en_val not in all_targets:
                        errors.append(f"Required terms.json English term '{en_val}' missing from bilingual labels_check.json")

    return {"valid": len(errors) == 0, "checks_run": 10, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit G04 figure & labels_check deliverables.")
    parser.add_argument("--case-json", type=Path, help="Optional case.json path (auto-discovered if omitted)")
    parser.add_argument("--input-dir", type=Path, help="Optional input directory override")
    parser.add_argument("--out-dir", type=Path, help="Output directory (defaults to /app/output or ./output)")
    parser.add_argument("--plan-json", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    report = audit_output(args.case_json, args.out_dir, args.plan_json, args.input_dir)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
