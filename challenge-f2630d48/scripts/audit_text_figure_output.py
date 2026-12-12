#!/usr/bin/env python3
"""13-point deterministic QA auditor for G04 (challenge-f2630d48)."""
from __future__ import annotations

import argparse, json, re, sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import apply_text_and_bilingual_layout as atbl  # noqa: E402
import inspect_text_figure_case as itfc  # noqa: E402

CJK_RE, LATIN_RE = re.compile(r"[\u4e00-\u9fff]"), re.compile(r"[A-Za-z]")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
ALLOWED_STATUS = {"completed", "success", "partial", "blocked", "cannot_determine", "failed"}
REQUIRED_TOP_KEYS = {"case_id", "status", "status_reason", "language_policy", "figure", "labels_check", "audit", "result", "evidence", "uncertainties"}


def audit_output(case_json_path: Path | None = None, out_dir: Path | None = None, plan_json_path: Path | None = None, input_dir: Path | None = None) -> dict[str, Any]:
    from PIL import Image  # type: ignore

    errors, warnings = [], []
    info = itfc.inspect_case(case_json_path, input_dir)
    if info.get("corrupt_inputs"):
        return {"valid": False, "checks_run": 1, "errors": [f"Corrupt input: {c}" for c in info["corrupt_inputs"]], "warnings": []}

    case_root = Path(info["input_dir"])
    case_meta, assets = itfc.load_case_meta(Path(info["case_json"]) if info.get("case_json") else None, case_root), itfc.find_case_assets(case_root)
    terms_data, font_rules = itfc.load_json_if(assets["terms_json"]), itfc.load_json_if(assets["font_rules"]) or {}
    task_txt = assets["task_md"].read_text(encoding="utf-8", errors="replace") if assets["task_md"] else ""
    expected_lang = itfc.detect_language_policy(task_txt, terms_data, case_meta, font_rules)
    resolved_out = (out_dir or (Path("/app/output") if Path("/app").exists() else Path("output"))).resolve()

    res_path = resolved_out / "result.json"
    if not res_path.is_file():
        return {"valid": False, "checks_run": 1, "errors": [f"Missing {res_path}"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
        if not isinstance(res, dict):
            raise ValueError("result.json must be a JSON object")
    except Exception as exc:
        return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json: {exc}"], "warnings": []}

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

    contract, fig_rel, labels_rel = case_meta.get("output_contract") or {}, "figure.png", "labels_check.json"
    allowed_files = {"result.json", fig_rel, labels_rel}
    if isinstance(contract, dict):
        for k, spec in contract.items():
            req, val = (spec.get("required", True), spec.get("value")) if isinstance(spec, dict) else (True, spec)
            if isinstance(spec, dict) and isinstance(res.get(k), dict):
                errors.append(f"output_contract spec dict '{k}' copied verbatim into result.json")
            if req and k not in res:
                errors.append(f"Missing contract key '{k}' in result.json")
            resolved = res.get(k) if isinstance(res.get(k), str) else val
            if isinstance(resolved, str):
                allowed_files.add(resolved)
                if not (fp := resolved_out / resolved).is_file() or fp.stat().st_size == 0:
                    errors.append(f"Missing or empty contract output file '{resolved}' for key '{k}'")
        fig_rel = str(res.get("figure") or (contract.get("figure") or {}).get("value") or fig_rel)
        labels_rel = str(res.get("labels_check") or (contract.get("labels_check") or {}).get("value") or labels_rel)

    if resolved_out.is_dir():
        sidecars = sorted(p.name for p in resolved_out.iterdir() if p.is_file() and not p.name.startswith(".") and p.name not in allowed_files)
        if sidecars:
            errors.append(f"Unrequested sidecar file(s) in {resolved_out.name}: {sidecars}")

    fig_path, in_w, in_h = resolved_out / fig_rel, 0, 0
    if not fig_path.is_file() or fig_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Missing or invalid PNG header in {fig_rel}")
    elif assets["png"] and assets["png"].is_file():
        in_info, out_info = itfc.inspect_png(assets["png"]), itfc.inspect_png(fig_path)
        if not in_info or in_info.get("corrupt") or not out_info or out_info.get("corrupt"):
            errors.append("Corrupt input or output PNG")
        else:
            in_w, in_h = int(in_info.get("width") or 0), int(in_info.get("height") or 0)
            if in_info.get("orientation") != out_info.get("orientation") or (in_w, in_h) != (out_info.get("width"), out_info.get("height")):
                errors.append("Canvas orientation or dimensions changed")

    lbl_path = resolved_out / labels_rel
    if not lbl_path.is_file():
        errors.append(f"Missing {labels_rel}")
    else:
        try:
            lbl_obj = json.loads(lbl_path.read_text(encoding="utf-8"))
            if not isinstance(lbl_obj, dict):
                raise ValueError("labels_check.json must be a JSON object")
        except Exception as exc:
            return {"valid": False, "checks_run": 5, "errors": errors + [f"Corrupt {labels_rel}: {exc}"], "warnings": warnings}
        labels = lbl_obj.get("labels") or []
        if not labels:
            errors.append(f"{labels_rel} contains zero label verification records")
        if expected_lang in ("zh", "en", "bilingual") and (actual_lang := str(lbl_obj.get("language_policy") or "")) and actual_lang != expected_lang:
            errors.append(f"Language policy drift: got '{actual_lang}', expected '{expected_lang}'")

        patch_boxes = [x.get("bbox") for x in labels if isinstance(x, dict) and isinstance(x.get("bbox"), list) and len(x.get("bbox")) == 4]
        if patch_boxes and assets["png"] and assets["png"].is_file() and fig_path.is_file() and fig_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
            with Image.open(assets["png"]) as bim, Image.open(fig_path) as fim:
                if bim.size == fim.size and (drift := atbl.compute_outside_changed(bim, fim, patch_boxes)) > 0:
                    errors.append(f"Non-target pixels modified outside patch bboxes: {drift} pixels drifted")

        all_targets = "\n".join(str(x.get("target_text") or "") for x in labels if isinstance(x, dict) and x.get("action") != "delete")
        for idx, item in enumerate(labels):
            if not isinstance(item, dict):
                errors.append(f"Label entry #{idx} is not an object")
                continue
            lid, act = item.get("id", f"L{idx+1}"), str(item.get("action") or "replace").lower()
            orig, targ = str(item.get("original_text") or ""), str(item.get("target_text") or "")
            for flag, bad_val, msg in (("verified", False, "not verified=true"), ("collision_free", False, "bbox collides/overflows"), ("in_canvas_bounds", False, "overflows canvas"), ("fits_bbox", False, "overflows bbox")):
                if (flag in ("verified", "collision_free") and item.get(flag) is not True) or (flag in ("in_canvas_bounds", "fits_bbox") and item.get(flag) is bad_val):
                    errors.append(f"Label {lid} {msg}")

            wrapped, b1, sz = item.get("wrapped_lines") or [], item.get("bbox"), float(item.get("font_size") or 0)
            if act != "delete" and targ:
                if not wrapped or "".join(re.sub(r"\s+", "", str(w)) for w in wrapped) != re.sub(r"\s+", "", targ):
                    errors.append(f"Dishonest/truncated wrapped_lines in {lid}: content dropped")
                if isinstance(b1, list) and len(b1) == 4 and sz > 0:
                    bw, bh = max(1.0, float(b1[2] - b1[0])), max(1.0, float(b1[3] - b1[1]))
                    max_est = max((itfc.estimate_text_width(str(ln), sz) for ln in wrapped), default=0.0)
                    if max_est > bw * 1.25 or len(wrapped) * sz > bh + 8.0:
                        errors.append(f"Dishonest fits_bbox in {lid}: ({max_est:.1f}w, {len(wrapped)*sz:.1f}h) exceeds {(bw, bh)}")

            if isinstance(b1, list) and len(b1) == 4 and in_w > 0:
                if not (0 <= b1[0] < b1[2] <= in_w and 0 <= b1[1] < b1[3] <= in_h):
                    errors.append(f"Label {lid} bbox {b1} exceeds canvas {(in_w, in_h)}")
                for other in labels[idx + 1 :]:
                    b2 = other.get("bbox") if isinstance(other, dict) else None
                    if isinstance(b2, list) and len(b2) == 4 and b1[0] < b2[2] and b1[2] > b2[0] and b1[1] < b2[3] and b1[3] > b2[1]:
                        errors.append(f"Label {lid} bbox {b1} overlaps {other.get('id', '?')} bbox {b2}")

            if act != "delete" and orig and orig != targ and orig in targ and expected_lang != "bilingual":
                errors.append(f"Source typo '{orig}' still present in {lid}")
            if expected_lang == "en" and CJK_RE.search(targ):
                errors.append(f"Forbidden Chinese in English-locked label {lid}")
            if expected_lang == "zh" and act == "translate" and targ and not CJK_RE.search(targ):
                errors.append(f"Missing Chinese translation in {lid}")
            if expected_lang == "bilingual" and act != "delete" and targ and not (CJK_RE.search(targ) and LATIN_RE.search(targ)):
                errors.append(f"Bilingual label {lid} missing ZH or EN component")
            if (expected_lang in ("zh", "bilingual") or CJK_RE.search(targ)) and isinstance(ff := item.get("font_family"), str) and ff and not any(k in ff.lower() for k in itfc.CJK_STACK_KEYS):
                errors.append(f"Label {lid} uses non-CJK font_family '{ff}'")

        if svg_cand := next((p for p in (resolved_out / "figure.svg", resolved_out.parent / "work" / "figure.svg") if p.is_file()), None):
            dom = itfc.inspect_svg_dom(svg_cand)
            if dom.get("corrupt"):
                errors.append(f"Corrupt output SVG: {dom.get('error')}")
            else:
                for key, msg in (("overflows", "SVG text overflow(s)"), ("overlaps", "SVG text/element overlap(s)")):
                    if dom.get(key):
                        errors.append(f"Unresolved {msg}: {dom[key]}")
                if (expected_lang in ("zh", "bilingual") or CJK_RE.search(all_targets)) and dom.get("font_stack_gaps"):
                    errors.append(f"SVG missing CJK fallback font stack: {dom['font_stack_gaps']}")

        if (plan_p := plan_json_path or next((p for p in (resolved_out.parent / "work" / "edit_plan.json", Path("/app/work/edit_plan.json")) if p.is_file()), None)) and plan_p.is_file():
            try:
                plan = json.loads(plan_p.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"Corrupt edit_plan.json: {exc}")
                plan = {}
            for p in (plan.get("patches") or []) if isinstance(plan, dict) else []:
                for sym in p.get("required_symbols") or []:
                    if sym not in all_targets:
                        errors.append(f"Missing required scientific symbol '{sym}'")
                for qual in p.get("required_qualifiers") or []:
                    if qual not in all_targets:
                        errors.append(f"Truncated/dropped required qualifier '{qual}'")
            if isinstance(plan, dict) and plan.get("strict_typography"):
                typo = itfc.analyze_typography([str(x.get("target_text") or "") for x in labels if isinstance(x, dict)], terms_data, font_rules, expected_lang)
                for key in ("unit_spacing_issues", "punctuation_issues", "dash_issues"):
                    if typo.get(key):
                        errors.append(f"Unresolved {key}: {typo[key]}")

        if isinstance(terms_data, dict):
            for t in (terms_data.get("terms") or terms_data.get("mappings") or []):
                if isinstance(t, dict):
                    zh_val, en_val = str(t.get("zh") or t.get("target") or "").strip(), str(t.get("en") or t.get("source") or "").strip()
                    for forb in (t.get("forbidden") or []):
                        if str(forb).strip() and str(forb).strip() in all_targets:
                            errors.append(f"Glossary drift: forbidden term '{forb}' present")
                    if expected_lang in ("zh", "bilingual") and zh_val and zh_val not in all_targets:
                        errors.append(f"Required terms.json Chinese term '{zh_val}' missing")
                    if expected_lang == "bilingual" and en_val and en_val not in all_targets:
                        errors.append(f"Required terms.json English term '{en_val}' missing")

    return {"valid": len(errors) == 0, "checks_run": 13, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit G04 figure & labels_check deliverables.")
    for f in ("--case-json", "--input-dir", "--out-dir", "--plan-json", "--out"):
        parser.add_argument(f, type=Path)
    args = parser.parse_args()
    encoded = json.dumps(report := audit_output(args.case_json, args.out_dir, args.plan_json, args.input_dir), ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0 if report["valid"] else 1

if __name__ == "__main__":
    sys.exit(main())
