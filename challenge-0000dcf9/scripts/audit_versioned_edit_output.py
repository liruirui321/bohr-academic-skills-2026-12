#!/usr/bin/env python3
"""
10-point deterministic QA auditor for G03 (challenge-0000dcf9).
Validates result.json, all output_contract files (figure.png, before_after.png, changes.md),
exact base version pinning (against versions.json), pixel-exact invariance outside target
edit bboxes and inside protected_regions, effective target-region change, prior confirmed
edits continuity, comparison strip dimensions, and honest provenance reporting.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_versioned_edit_case as ivec  # noqa: E402


def _clamp(bbox: list[int], w: int, h: int) -> tuple[int, int, int, int]:
    x1 = max(0, min(w - 1, int(bbox[0])))
    y1 = max(0, min(h - 1, int(bbox[1])))
    x2 = max(x1 + 1, min(w, int(bbox[2])))
    y2 = max(y1 + 1, min(h, int(bbox[3])))
    return x1, y1, x2, y2


def audit_output(
    case_json_path: Path,
    out_dir: Path,
    plan_json_path: Path | None = None,
    max_outside_drift_pixels: int = 0,
) -> dict[str, Any]:
    from PIL import Image  # type: ignore

    errors: list[str] = []
    warnings: list[str] = []

    case_meta = json.loads(case_json_path.read_text(encoding="utf-8"))
    case_root = case_json_path.parent
    info = ivec.inspect_case(case_json_path)
    lineage = info["version_lineage"]
    plan = json.loads(plan_json_path.read_text(encoding="utf-8")) if plan_json_path and plan_json_path.is_file() else {}

    # 1. result.json existence & case_id match
    res_path = out_dir / "result.json"
    if not res_path.is_file():
        return {"valid": False, "checks_run": 1, "errors": ["Missing /app/output/result.json"], "warnings": []}
    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json: {exc}"], "warnings": []}

    cid = case_meta.get("case_id")
    if cid and res.get("case_id") != cid:
        errors.append(f"case_id mismatch in result.json: {res.get('case_id')!r} != {cid!r}")

    # 2. output_contract keys & non-empty files
    contract = case_meta.get("output_contract") or {}
    fig_rel = "figure.png"
    cmp_rel = "before_after.png"
    chg_rel = "changes.md"
    if isinstance(contract, dict):
        for k, spec in contract.items():
            req = spec.get("required", True) if isinstance(spec, dict) else True
            val = spec.get("value") if isinstance(spec, dict) else spec
            if req and k not in res:
                errors.append(f"Missing contract key '{k}' in result.json")
            rel = res.get(k) or val
            if isinstance(rel, str):
                fpath = out_dir / rel
                if not fpath.is_file() or fpath.stat().st_size == 0:
                    errors.append(f"Missing or empty contract output file '{rel}' for key '{k}'")
        if isinstance(contract.get("figure"), dict) and contract["figure"].get("value"):
            fig_rel = str(res.get("figure") or contract["figure"]["value"])
        if isinstance(contract.get("comparison"), dict) and contract["comparison"].get("value"):
            cmp_rel = str(res.get("comparison") or contract["comparison"]["value"])
        if isinstance(contract.get("changes"), dict) and contract["changes"].get("value"):
            chg_rel = str(res.get("changes") or contract["changes"]["value"])

    # 3. Base version pinning verification
    expected_base_image = str(lineage.get("base_image") or "")
    expected_base_version = str(lineage.get("base_version") or "")
    vl = res.get("version_lineage") or {}
    actual_base_image = str(vl.get("base_image") or "")
    actual_base_version = str(vl.get("base_version") or "")
    if expected_base_image and actual_base_image != expected_base_image:
        errors.append(f"Wrong base image pinned: got {actual_base_image!r}, expected {expected_base_image!r}")
    if expected_base_version and actual_base_version and actual_base_version != expected_base_version:
        errors.append(f"Wrong base version pinned: got {actual_base_version!r}, expected {expected_base_version!r}")

    # Locate actual pinned base image on disk for direct pixel verification
    base_disk = None
    if expected_base_image:
        base_disk = (case_root / expected_base_image) if (case_root / expected_base_image).is_file() else next(
            (p for p in case_root.rglob("*") if p.is_file() and p.name.lower() == Path(expected_base_image).name.lower()),
            None,
        )

    # 4. figure.png validity & dimension match against pinned base
    fig_path = out_dir / fig_rel
    base_w, base_h = 0, 0
    if not fig_path.is_file() or fig_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Missing or invalid PNG header in {fig_rel}")
    elif base_disk and base_disk.is_file():
        with Image.open(base_disk) as bim, Image.open(fig_path) as fim:
            base_w, base_h = bim.size
            if fim.size != bim.size:
                errors.append(f"Output figure.png dimensions {fim.size} != pinned base {bim.size}")

    # 5. before_after.png validity & side-by-side layout check
    cmp_path = out_dir / cmp_rel
    if not cmp_path.is_file() or cmp_path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        errors.append(f"Missing or invalid PNG header in {cmp_rel}")
    else:
        try:
            with Image.open(cmp_path) as cim:
                cw, ch = cim.size
                if cw <= ch and base_w > 0 and base_w >= base_h:
                    warnings.append(f"before_after.png is not wider than tall ({cw}x{ch})")
                if cw < 200 or ch < 100:
                    errors.append(f"before_after.png unexpectedly tiny ({cw}x{ch})")
        except Exception as exc:
            errors.append(f"Unreadable {cmp_rel}: {exc}")

    # 6. changes.md check
    chg_path = out_dir / chg_rel
    if not chg_path.is_file():
        errors.append(f"Missing {chg_rel}")
    else:
        chg_txt = chg_path.read_text(encoding="utf-8", errors="replace").strip()
        if not chg_txt:
            errors.append(f"Empty {chg_rel}")
        elif expected_base_image and expected_base_image not in chg_txt and expected_base_version not in chg_txt:
            errors.append(f"{chg_rel} does not record pinned base version '{expected_base_version}' / '{expected_base_image}'")

    # 7-8. Direct pixel invariance outside edit_bboxes & effective target modification
    man_rel = str(res.get("edit_manifest") or "edit_manifest.json")
    man_path = out_dir / man_rel
    man = json.loads(man_path.read_text(encoding="utf-8")) if man_path.is_file() else {}
    raw_boxes = (
        [e.get("bbox") for e in (plan.get("edits") or []) if isinstance(e.get("bbox"), list)]
        or man.get("edit_bboxes")
        or []
    )

    if base_disk and base_disk.is_file() and fig_path.is_file() and fig_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
        with Image.open(base_disk) as bim, Image.open(fig_path) as fim:
            if bim.size == fim.size:
                w, h = bim.size
                edit_boxes = [_clamp(b, w, h) for b in raw_boxes if isinstance(b, list) and len(b) == 4]
                if not edit_boxes:
                    errors.append("No target edit_bboxes declared; cannot verify surgical scope isolation")
                else:
                    b_px = bim.convert("RGB").load()
                    f_px = fim.convert("RGB").load()
                    inside = [[False] * w for _ in range(h)]
                    for x1, y1, x2, y2 in edit_boxes:
                        for yy in range(y1, y2):
                            row = inside[yy]
                            for xx in range(x1, x2):
                                row[xx] = True
                    out_changed = 0
                    tgt_changed = 0
                    for yy in range(h):
                        row = inside[yy]
                        for xx in range(w):
                            differs = b_px[xx, yy] != f_px[xx, yy]
                            if row[xx]:
                                if differs:
                                    tgt_changed += 1
                            elif differs:
                                out_changed += 1
                    if out_changed > max_outside_drift_pixels:
                        errors.append(
                            f"Protected/outside-edit region modified: {out_changed} pixels drifted (limit={max_outside_drift_pixels})"
                        )
                    if tgt_changed == 0:
                        errors.append("No-op edit detected: 0 pixels changed inside target edit_bboxes")

                    # Check explicit protected_regions if defined
                    prot_list = (plan.get("protected_regions") or []) + (lineage.get("protected_regions") or [])
                    for p in prot_list:
                        pb = p.get("bbox") if isinstance(p, dict) else None
                        if isinstance(pb, list) and len(pb) == 4:
                            px1, py1, px2, py2 = _clamp(pb, w, h)
                            p_drift = sum(
                                1
                                for yy in range(py1, py2)
                                for xx in range(px1, px2)
                                if not inside[yy][xx] and b_px[xx, yy] != f_px[xx, yy]
                            )
                            if p_drift > 0:
                                errors.append(f"Protected region '{p.get('id', '?')}' altered ({p_drift} pixels)")

    # 9. Prior confirmed edits continuity
    exp_priors = lineage.get("prior_confirmed_edits") or []
    if exp_priors:
        if vl.get("prior_confirmed_edits_preserved") is not True:
            errors.append("result.json does not confirm prior_confirmed_edits_preserved=true")
        act_priors = {str(p.get("id")): p for p in (vl.get("prior_confirmed_edits") or []) if isinstance(p, dict)}
        for ep in exp_priors:
            pid = str(ep.get("id"))
            if pid not in act_priors or act_priors[pid].get("preserved") is not True:
                errors.append(f"Prior confirmed edit '{pid}' missing or not marked preserved=true")

    # 10. Verification metadata sanity
    verif = res.get("verification") or {}
    if verif.get("protected_regions_intact") is False:
        errors.append("result.json reports protected_regions_intact=false")

    return {
        "valid": len(errors) == 0,
        "checks_run": 10,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="10-point deterministic QA auditor for G03")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--plan-json", type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--out", type=Path, help="Optional JSON report path")
    parser.add_argument("--max-outside-drift", type=int, default=0)
    args = parser.parse_args()

    report = audit_output(args.case_json, args.out_dir, args.plan_json, args.max_outside_drift)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
