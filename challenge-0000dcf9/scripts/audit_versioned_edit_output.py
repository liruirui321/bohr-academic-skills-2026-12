#!/usr/bin/env python3
"""12-point symmetric & anti-dishonesty QA auditor for G03 (challenge-0000dcf9)."""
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
import apply_local_versioned_edit as alve  # noqa: E402
import inspect_versioned_edit_case as ivec  # noqa: E402

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
ALLOWED_STATUS = {"completed", "success", "partial", "blocked", "cannot_determine", "failed"}
REQUIRED_TOP_KEYS = {"case_id", "status", "status_reason", "figure", "comparison", "changes", "version_lineage", "verification", "result", "evidence", "uncertainties"}


def _check_dom_invariants(pre: dict[str, Any], post: dict[str, Any], plan: dict[str, Any], locked_ids: set[str], errors: list[str]) -> None:
    if pre.get("corrupt") or post.get("corrupt"):
        errors.append(f"Corrupt DOM file: {pre.get('error') or post.get('error')}")
        return
    tids = {str(t) for e in (plan.get("edits") or []) for t in (e.get("target_ids") or ([e["target_id"]] if e.get("target_id") else []))}
    for lid in locked_ids:
        if lid in tids and not any(str(e.get("action") or "").lower() == "restore_region" and lid in (e.get("target_ids") or [e.get("target_id")]) for e in (plan.get("edits") or [])):
            errors.append(f"Edit targets locked_id '{lid}'")
        if lid in pre["elements"] and pre["elements"][lid]["sha256"] != post["elements"].get(lid, {}).get("sha256"):
            errors.append(f"Locked element '{lid}' mutated")
    if pre["global_hashes"] != post["global_hashes"]:
        errors.append("Global attributes/viewBox/defs drifted during local edit")
    errors.extend(f"Unauthorized mutation of non-target element '{eid}'" for eid, pinfo in pre["elements"].items() if eid not in tids and pinfo["sha256"] != post["elements"].get(eid, {}).get("sha256"))
    if tids and not any(pre["elements"].get(t, {}).get("sha256") != post["elements"].get(t, {}).get("sha256") for t in tids):
        errors.append("No-op DOM edit: target_ids unchanged")


def audit_output(case_json_path: Path | None = None, out_dir: Path | None = None, plan_json_path: Path | None = None, max_outside_drift_pixels: int = 0, input_dir: Path | None = None) -> dict[str, Any]:
    from PIL import Image, ImageChops  # type: ignore

    errors, warnings = [], []
    info = ivec.inspect_case(case_json_path, input_dir)
    if info.get("corrupt_inputs"):
        return {"valid": False, "checks_run": 1, "errors": info["corrupt_inputs"], "warnings": []}
    case_root, lineage = Path(info["input_dir"]), info["version_lineage"]
    case_meta = ivec.load_case_meta(Path(info["case_json"]) if info.get("case_json") else None, case_root)
    resolved_out = (out_dir or (Path("/app/output") if Path("/app").exists() else Path("output"))).resolve()
    plan_p = plan_json_path or next((p for p in (resolved_out.parent / "work" / "edit_plan.json", Path("/app/work/edit_plan.json")) if p.is_file()), None)
    try:
        plan = json.loads(plan_p.read_text(encoding="utf-8")) if plan_p and plan_p.is_file() else {}
    except Exception as exc:
        return {"valid": False, "checks_run": 1, "errors": [f"Corrupt edit_plan.json: {exc}"], "warnings": []}
    if not (res_path := resolved_out / "result.json").is_file():
        return {"valid": False, "checks_run": 1, "errors": [f"Missing {res_path}"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json: {exc}"], "warnings": []}
    if not isinstance(res, dict):
        return {"valid": False, "checks_run": 2, "errors": ["result.json must be a JSON object"], "warnings": []}
    cid, missing_top = case_meta.get("case_id"), sorted(REQUIRED_TOP_KEYS - set(res.keys()))
    errors.extend(msg for cond, msg in (
        (bool(cid and res.get("case_id") != cid), f"case_id mismatch: {res.get('case_id')!r} != {cid!r}"),
        (res.get("status") not in ALLOWED_STATUS, f"Invalid status: {res.get('status')!r}"),
        (not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip(), "status_reason must be non-empty"),
        (bool(PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False))), "result.json contains placeholder text"),
        (any(bk in res for bk in ("result.json", "result_json")), "Forbidden path-spec key in result.json"),
        (bool(missing_top), f"Asymmetric result.json missing keys: {missing_top}"),
    ) if cond)
    contract, fig_rel, cmp_rel, chg_rel = case_meta.get("output_contract") or {}, "figure.png", "before_after.png", "changes.md"
    allowed_files = {"result.json", fig_rel, cmp_rel, chg_rel}
    if isinstance(contract, dict):
        for k, spec in contract.items():
            req, val = (spec.get("required", True), spec.get("value")) if isinstance(spec, dict) else (True, spec)
            if isinstance(spec, dict) and isinstance(res.get(k), dict):
                errors.append(f"output_contract spec dict '{k}' copied verbatim")
            if req and k not in res:
                errors.append(f"Missing contract key '{k}'")
            if isinstance(rel := (res.get(k) if isinstance(res.get(k), str) else val), str):
                allowed_files.add(rel)
                if not (fp := resolved_out / rel).is_file() or fp.stat().st_size == 0:
                    errors.append(f"Missing/empty contract output '{rel}' for '{k}'")
        fig_rel = str(res.get("figure") or (contract.get("figure") or {}).get("value") or fig_rel)
        cmp_rel = str(res.get("comparison") or (contract.get("comparison") or {}).get("value") or cmp_rel)
        chg_rel = str(res.get("changes") or (contract.get("changes") or {}).get("value") or chg_rel)
    if sidecars := sorted(p.name for p in resolved_out.iterdir() if p.is_file() and not p.name.startswith(".") and p.name not in allowed_files):
        errors.append(f"Unrequested sidecar(s) in {resolved_out.name}: {sidecars}")
    exp_img, exp_ver, vl = str(lineage.get("base_image") or ""), str(lineage.get("base_version") or ""), res.get("version_lineage") or {}
    if exp_img and str(vl.get("base_image") or "") != exp_img:
        errors.append(f"Wrong base_image: {vl.get('base_image')!r} != {exp_img!r}")
    if exp_ver and vl.get("base_version") and str(vl.get("base_version")) != exp_ver:
        errors.append(f"Wrong base_version: {vl.get('base_version')!r} != {exp_ver!r}")
    base_disk = ivec.resolve_case_file(exp_img, case_root) if exp_img else None
    fig_path, cmp_path, chg_path, base_w, base_h = resolved_out / fig_rel, resolved_out / cmp_rel, resolved_out / chg_rel, 0, 0
    if not fig_path.is_file() or fig_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Missing or invalid PNG header in {fig_rel}")
    elif base_disk and base_disk.is_file() and base_disk.suffix.lower() != ".svg":
        with Image.open(base_disk) as bim, Image.open(fig_path) as fim:
            base_w, base_h = bim.size
            if fim.size != bim.size:
                errors.append(f"Output {fig_rel} dimensions {fim.size} != base {bim.size}")
    if not cmp_path.is_file() or cmp_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Missing or invalid PNG header in {cmp_rel}")
    else:
        try:
            with Image.open(cmp_path) as cim:
                if cim.size[0] <= cim.size[1] and base_w >= base_h > 0:
                    warnings.append(f"{cmp_rel} is not wider than tall ({cim.size[0]}x{cim.size[1]})")
                if cim.size[0] < 200 or cim.size[1] < 100:
                    errors.append(f"{cmp_rel} unexpectedly tiny ({cim.size[0]}x{cim.size[1]})")
        except Exception as exc:
            errors.append(f"Unreadable {cmp_rel}: {exc}")
    if not chg_path.is_file() or not (chg_txt := chg_path.read_text(encoding="utf-8", errors="replace").strip()):
        errors.append(f"Missing or empty {chg_rel}")
    elif exp_img and exp_img not in chg_txt and exp_ver not in chg_txt:
        errors.append(f"{chg_rel} does not record pinned base '{exp_ver}' / '{exp_img}'")
    verif, res_body = res.get("verification") or {}, res.get("result") or {}
    man_p = next((p for p in (resolved_out / "edit_manifest.json", resolved_out.parent / "work" / "edit_manifest.json") if p.is_file()), None)
    try:
        man = json.loads(man_p.read_text(encoding="utf-8")) if man_p else {}
    except Exception as exc:
        errors.append(f"Corrupt edit_manifest.json: {exc}")
        man = {}
    raw_boxes = [e.get("bbox") for e in (plan.get("edits") or []) if isinstance(e, dict) and isinstance(e.get("bbox"), list)] or verif.get("edit_bboxes") or res_body.get("edit_bboxes") or man.get("edit_bboxes") or []
    svg_out = next((p for p in (resolved_out / str((contract.get("figure_svg") or {}).get("value") or "figure.svg"), resolved_out.parent / "work" / "revised.svg") if p.is_file()), None)
    locked_ids, post_dom = set(str(x) for x in (plan.get("locked_ids") or []) + (lineage.get("locked_ids") or [])), None
    if base_disk and base_disk.suffix.lower() == ".svg":
        if not svg_out:
            errors.append("Missing revised SVG output")
        else:
            post_dom = ivec.inspect_svg_dom(svg_out)
            _check_dom_invariants(ivec.inspect_svg_dom(base_disk), post_dom, plan, locked_ids, errors)
    elif (sc_in := ivec.find_case_assets(case_root).get("scene_json")) and (sc_out := resolved_out.parent / "work" / "revised_scene.json").is_file():
        _check_dom_invariants(ivec.inspect_scene_json(sc_in), ivec.inspect_scene_json(sc_out), plan, locked_ids, errors)
    if base_disk and base_disk.is_file() and base_disk.suffix.lower() != ".svg" and fig_path.is_file() and fig_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
        with Image.open(base_disk) as bim, Image.open(fig_path) as fim:
            if bim.size == fim.size:
                w, h = bim.size
                if not (edit_boxes := [ivec.clamp_bbox(b, w, h) for b in raw_boxes if isinstance(b, list) and len(b) == 4]):
                    errors.append("No target edit_bboxes declared")
                else:
                    stats = alve.compute_pixel_stats(bim, fim, edit_boxes)
                    if stats["outside_changed_pixels"] > max_outside_drift_pixels:
                        errors.append(f"Protected/outside-edit region modified: {stats['outside_changed_pixels']} pixels drifted")
                    if stats["target_changed_pixels"] == 0:
                        errors.append("No-op edit detected: 0 pixels changed inside target edit_bboxes")
                    nr_boxes = [ivec.clamp_bbox(e["bbox"], w, h) for e in (plan.get("edits") or []) if isinstance(e, dict) and isinstance(e.get("bbox"), list) and len(e["bbox"]) == 4 and str(e.get("action") or "").lower() != "restore_region"] or (edit_boxes if not (plan.get("edits") or []) else [])
                    nr_mask = alve.build_edit_mask((w, h), nr_boxes)
                    dr, dg, db = ImageChops.difference(bim.convert("RGB"), fim.convert("RGB")).split()
                    any_diff = ImageChops.lighter(dr, ImageChops.lighter(dg, db)).point(lambda v: 255 if v > 0 else 0)
                    for p in (plan.get("protected_regions") or []) + (lineage.get("protected_regions") or []):
                        if isinstance(p, dict) and isinstance(pb := p.get("bbox"), list) and len(pb) == 4:
                            pmask = Image.new("L", (w, h), 0)
                            pmask.paste(255, ivec.clamp_bbox(pb, w, h))
                            if p_drift := ImageChops.darker(any_diff, pmask).histogram()[255]:
                                errors.append(f"Protected region '{p.get('id', '?')}' altered ({p_drift} pixels)")
                            if overlap_px := ImageChops.darker(pmask, nr_mask).histogram()[255]:
                                errors.append(f"Edit bbox overlaps protected region '{p.get('id', '?')}' ({overlap_px} pixels)")
    if exp_priors := (lineage.get("prior_confirmed_edits") or []):
        if vl.get("prior_confirmed_edits_preserved") is not True:
            errors.append("result.json does not confirm prior_confirmed_edits_preserved=true")
        act_priors = {str(p.get("id")): p for p in (vl.get("prior_confirmed_edits") or []) if isinstance(p, dict)}
        for ep in exp_priors:
            pid = str(ep.get("id"))
            if pid not in act_priors or act_priors[pid].get("preserved") is not True:
                errors.append(f"Prior edit '{pid}' missing or not preserved=true")
            elif (psrc := ep.get("source_image")) and (sp := ivec.resolve_case_file(str(psrc), case_root)):
                if sp.suffix.lower() in (".png", ".jpg", ".jpeg") and isinstance(ep.get("bbox"), list) and len(ep["bbox"]) == 4 and fig_path.is_file():
                    with Image.open(sp) as sim, Image.open(fig_path) as fim:
                        if sim.size == fim.size and sim.convert("RGB").crop(cb := ivec.clamp_bbox(ep["bbox"], *fim.size)).tobytes() != fim.convert("RGB").crop(cb).tobytes():
                            errors.append(f"Dishonest preserved=true on '{pid}': differs from {sp.name} in {cb}")
                elif sp.suffix.lower() == ".svg" and post_dom and ep.get("target_id") and ivec.inspect_svg_dom(sp)["elements"].get(tid := str(ep["target_id"]), {}).get("sha256") != post_dom["elements"].get(tid, {}).get("sha256"):
                    errors.append(f"Dishonest preserved=true on '{pid}': SVG '{tid}' differs from {sp.name}")
    if verif.get("protected_regions_intact") is False:
        errors.append("result.json reports protected_regions_intact=false")
    if isinstance(dd := verif.get("dom_diff"), dict) and dd.get("freeze_zone_violations"):
        errors.append(f"Freeze-zone violations reported: {dd['freeze_zone_violations']}")
    return {"valid": len(errors) == 0, "checks_run": 12, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="12-point deterministic QA auditor for G03")
    for flg in ("--case-json", "--input-dir", "--plan-json", "--out-dir", "--out"):
        ap.add_argument(flg, type=Path)
    ap.add_argument("--max-outside-drift", type=int, default=0)
    args = ap.parse_args()
    report = audit_output(args.case_json, args.out_dir, args.plan_json, args.max_outside_drift, args.input_dir)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["valid"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
