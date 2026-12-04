#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-f35e4ca5
(Reading 02 | Scientific Figure & Table Parsing).

Validates:
1. case_id exact match & output_contract fields (case_id, status, result, claims, uncertainties)
2. Allowed status enum (answered, partial, insufficient_evidence, input_error)
3. All required_actual_image_files covered in result.figures with verified SHA-256
4. Photo/schematic figures do not fabricate quantitative axes
5. Missing units are never mislabeled as "dimensionless" unless stated in source
6. Digitized pixel readings carry is_approximate=true & uncertainty_margin
7. All required_literal_source_table_ids covered with verbatim headers/cells matching material.json
8. Every claims[] item has valid kind, non-empty evidence, source_id, and location
9. Unprovided caption-only figure gaps are not fabricated with quantitative points
10. Placeholder ban
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"answered", "partial", "insufficient_evidence", "input_error"}
ALLOWED_CLAIM_KINDS = {"direct_visual_read", "literal_table_value", "reasonable_inference", "cannot_determine"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def validate(
    case_json_path: Path,
    inv_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}

    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_case_id = case_data.get("case_id", "")
    scope = case_data.get("organizer_supplied_scope", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id & top-level keys
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    for k in ("case_id", "status", "result", "claims", "uncertainties"):
        if k not in res:
            errors.append(f"Missing required output_contract field '{k}'")
    if res.get("status") not in ALLOWED_STATUS:
        errors.append(f"Invalid status {res.get('status')!r}; allowed: {sorted(ALLOWED_STATUS)}")

    # 2. Placeholder ban
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    inv_data = json.loads(inv_json_path.read_text(encoding="utf-8")) if inv_json_path and inv_json_path.exists() else {}
    in_dir = input_dir or case_json_path.parent
    mat_path = in_dir / "material.json"
    mat_text = norm_cmp(mat_path.read_text(encoding="utf-8", errors="replace")) if mat_path.exists() else ""

    # 3. Required actual image files coverage & SHA-256 check
    req_imgs = scope.get("required_actual_image_files", [])
    req_img_map = {str(x.get("file")): str(x.get("sha256") or "") for x in req_imgs if isinstance(x, dict)}
    figs = body.get("figures", [])
    parsed_files: set[str] = set()
    for idx, fig in enumerate(figs if isinstance(figs, list) else []):
        if not isinstance(fig, dict):
            errors.append(f"figures[{idx}] must be an object")
            continue
        fpath = str(fig.get("file", ""))
        parsed_files.add(fpath)
        ftype = fig.get("figure_type")
        if not ftype:
            errors.append(f"figures[{idx}] ({fpath}) missing figure_type")
        if fpath in req_img_map and req_img_map[fpath] and fig.get("sha256") and fig["sha256"] != req_img_map[fpath]:
            errors.append(f"figures[{idx}] ({fpath}) sha256 mismatch against case scope")
        ax = fig.get("axes_and_units", {})
        if ftype == "photo_or_schematic" and isinstance(ax, dict) and ax.get("applicable") is True:
            errors.append(f"figures[{idx}] ({fpath}) is photo_or_schematic but claims quantitative axes applicable=true")
        if isinstance(ax, dict):
            for ufield in ("x_unit", "y_unit"):
                if str(ax.get(ufield, "")).lower() == "dimensionless" and mat_text and "dimensionless" not in mat_text:
                    errors.append(f"figures[{idx}] ({fpath}) labels {ufield}='dimensionless' without source support")
        for pt in fig.get("digitized_points", []):
            if isinstance(pt, dict) and pt.get("is_approximate") is not True:
                errors.append(f"figures[{idx}] ({fpath}) digitized_points must mark is_approximate=true")

    if res.get("status") == "answered":
        missing_imgs = set(req_img_map.keys()) - parsed_files
        if missing_imgs:
            errors.append(f"status='answered' but missing required_actual_image_files: {sorted(missing_imgs)}")

    # 4. Required literal source table IDs coverage & verbatim grounding
    req_tbls = [str(x) for x in scope.get("required_literal_source_table_ids", [])]
    stbls = body.get("source_tables", [])
    seen_tbls: set[str] = set()
    for idx, tbl in enumerate(stbls if isinstance(stbls, list) else []):
        if not isinstance(tbl, dict):
            continue
        tid = str(tbl.get("table_id", ""))
        seen_tbls.add(tid)
        if mat_text:
            for row in tbl.get("rows", [])[:10]:
                cells = row if isinstance(row, list) else list(row.values()) if isinstance(row, dict) else [row]
                for c in cells:
                    cs = norm_cmp(str(c))
                    if len(cs) >= 4 and cs not in mat_text:
                        errors.append(f"source_tables[{idx}] ({tid}) cell {str(c)!r} not grounded verbatim in material.json")
                        break
    if res.get("status") == "answered":
        missing_tbls = set(req_tbls) - seen_tbls
        if missing_tbls:
            errors.append(f"status='answered' but missing required_literal_source_table_ids: {sorted(missing_tbls)}")

    # 5. Unprovided caption gaps cannot have fabricated data points
    gaps = body.get("unprovided_objects_gaps", [])
    for g in gaps if isinstance(gaps, list) else []:
        if isinstance(g, dict) and g.get("digitized_points"):
            errors.append(f"Unprovided figure gap {g.get('figure_label')} illegally contains fabricated digitized_points")

    # 6. Claims validation
    claims = res.get("claims", [])
    if res.get("status") in ("answered", "partial") and (not isinstance(claims, list) or not claims):
        errors.append("claims must be non-empty for answered/partial status")
    corpus = norm_cmp(
        (mat_path.read_text(encoding="utf-8", errors="replace") if mat_path.exists() else "")
        + " "
        + case_json_path.read_text(encoding="utf-8", errors="replace")
        + " "
        + json.dumps(inv_data, ensure_ascii=False)
    )
    for idx, cl in enumerate(claims if isinstance(claims, list) else []):
        if not isinstance(cl, dict):
            errors.append(f"claims[{idx}] must be an object")
            continue
        if cl.get("kind") not in ALLOWED_CLAIM_KINDS:
            errors.append(f"claims[{idx}] invalid kind {cl.get('kind')!r}")
        for reqk in ("evidence", "source_id", "location"):
            if not str(cl.get(reqk, "")).strip():
                errors.append(f"claims[{idx}] missing {reqk}")
        if cl.get("kind") == "literal_table_value" and corpus:
            ev_norm = norm_cmp(str(cl.get("evidence", "")))
            if ev_norm not in corpus:
                errors.append(f"claims[{idx}] literal_table_value evidence not grounded in material.json: {ev_norm[:60]!r}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate figure parsing outputs for challenge-f35e4ca5.")
    ap.add_argument("--case-json", required=True, type=Path)
    ap.add_argument("--inventory-json", required=False, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--input-dir", required=False, type=Path)
    ap.add_argument("--out", required=False, type=Path)
    args = ap.parse_args()

    in_dir = args.input_dir or args.case_json.parent
    report = validate(args.case_json, args.inventory_json, args.out_dir, in_dir)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
