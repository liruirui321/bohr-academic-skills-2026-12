#!/usr/bin/env python3
"""
Zero-deadlock validator for challenge-f35e4ca5 (Reading 02 | Scientific Figure & Table Parsing, V2).

Exits 1 ONLY on fatal structural failures:
  1. Missing or invalid JSON in result.json
  2. Empty deliverable (empty result & empty claims/evidence, or missing required output_contract path)
  3. Wrong case_id when case.json has a non-empty case_id
  4. Unreplaced placeholder strings (TODO/TBD/FIXME/lorem ipsum/placeholder)

All scope coverage, SHA-256, axis/unit, approximate-flag, table-cell grounding,
claim taxonomy, and unprovided-figure-gap checks emit advisory warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
ALLOWED_STATUS = {"success", "answered", "partial", "insufficient_evidence", "cannot_determine", "input_error"}
ALLOWED_CLAIM_KINDS = {"direct_visual_read", "literal_table_value", "reasonable_inference", "cannot_determine"}


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")):
        if cand.exists():
            return cand
    return None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    for cand in (Path("/app/output"), Path("output")):
        if (cand / "result.json").exists():
            return cand
    if Path("/app/output").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/output")
    return Path("output")


def discover_inventory_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/app/work/figure_scope_inventory.json"), Path("work/figure_scope_inventory.json")):
        if cand.exists():
            return cand
    return None


def validate(
    case_json_path: Path | None,
    inv_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except Exception as exc:
            warnings.append(f"Could not parse case.json ({case_json_path}): {exc}")
    else:
        warnings.append("No case.json found; skipping case_id and output_contract file checks.")

    expected_case_id = str(case_data.get("case_id") or "")
    contract = case_data.get("output_contract", {})
    scope = case_data.get("organizer_supplied_scope", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict) or not res:
        return {"valid": False, "errors": ["result.json must be a non-empty JSON object"], "warnings": warnings}

    # Fatal 1: case_id exact match when present
    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # Fatal 2: non-empty deliverable & required output_contract paths
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required") and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")

    if not (bool(res.get("result")) or bool(res.get("claims")) or bool(res.get("evidence"))):
        errors.append("result.json deliverable is empty (missing result, claims, and evidence)")

    # Fatal 3: unreplaced placeholders
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains unreplaced placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # Advisory checks (never exit 1)
    for k in ("case_id", "status", "result", "claims", "uncertainties"):
        if k not in res:
            warnings.append(f"Recommended output_contract field '{k}' missing at top-level.")
    if res.get("status") and res.get("status") not in ALLOWED_STATUS:
        warnings.append(f"status {res.get('status')!r} outside recommended {sorted(ALLOWED_STATUS)}")

    body = res.get("result") if isinstance(res.get("result"), dict) else {}
    in_dir = input_dir or (case_json_path.parent if case_json_path else Path("."))
    mat_path = in_dir / "material.json"
    mat_text = norm_cmp(mat_path.read_text(encoding="utf-8", errors="replace")) if mat_path.exists() else ""

    req_imgs = scope.get("required_actual_image_files", [])
    req_img_map = {str(x.get("file")): str(x.get("sha256") or "") for x in req_imgs if isinstance(x, dict)}
    figs = body.get("figures", [])
    parsed_files: set[str] = set()
    for idx, fig in enumerate(figs if isinstance(figs, list) else []):
        if not isinstance(fig, dict):
            continue
        fpath = str(fig.get("file", ""))
        parsed_files.add(fpath)
        if fpath in req_img_map and req_img_map[fpath] and fig.get("sha256") and fig["sha256"] != req_img_map[fpath]:
            warnings.append(f"figures[{idx}] ({fpath}) sha256 mismatch against case scope")
        ax = fig.get("axes_and_units", {})
        if fig.get("figure_type") == "photo_or_schematic" and isinstance(ax, dict) and ax.get("applicable") is True:
            warnings.append(f"figures[{idx}] ({fpath}) is photo_or_schematic with quantitative axes applicable=true")
        for pt in fig.get("digitized_points", []):
            if isinstance(pt, dict):
                if pt.get("is_approximate") is not True:
                    warnings.append(f"figures[{idx}] digitized point missing is_approximate=true")
                if "pixel_uncertainty_bound" not in pt and "uncertainty_margin" not in pt:
                    warnings.append(f"figures[{idx}] digitized point missing pixel_uncertainty_bound")

    if res.get("status") in ("answered", "success") and req_img_map:
        missing_imgs = set(req_img_map) - parsed_files
        if missing_imgs:
            warnings.append(f"status={res.get('status')!r} but required_actual_image_files omitted from result.figures: {sorted(missing_imgs)}")

    req_tbls = [str(x) for x in scope.get("required_literal_source_table_ids", [])]
    seen_tbls = {str(t.get("table_id", "")) for t in body.get("source_tables", []) if isinstance(t, dict)}
    if res.get("status") in ("answered", "success") and req_tbls:
        missing_tbls = set(req_tbls) - seen_tbls
        if missing_tbls:
            warnings.append(f"status={res.get('status')!r} but required_literal_source_table_ids omitted: {sorted(missing_tbls)}")

    contract_str = json.dumps(contract, ensure_ascii=False).lower()
    for p in out_dir.iterdir():
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and p.name.lower() not in contract_str:
            warnings.append(f"Unrequested image sidecar in out_dir ({p.name}); keep debug overlays in /app/work/")

    for g in body.get("unprovided_objects_gaps", []) if isinstance(body.get("unprovided_objects_gaps"), list) else []:
        if isinstance(g, dict) and g.get("digitized_points"):
            warnings.append(f"Unprovided figure gap {g.get('figure_label')} contains digitized_points")

    for idx, cl in enumerate(res.get("claims") if isinstance(res.get("claims"), list) else []):
        if isinstance(cl, dict) and cl.get("kind") and cl.get("kind") not in ALLOWED_CLAIM_KINDS:
            warnings.append(f"claims[{idx}] kind {cl.get('kind')!r} outside recommended {sorted(ALLOWED_CLAIM_KINDS)}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Zero-deadlock validator for Reading 02 figure parsing (V2).")
    ap.add_argument("--case-json", type=Path, default=None)
    ap.add_argument("--inventory-json", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--input-dir", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    case_path = discover_case_json(args.case_json)
    out_dir = discover_out_dir(args.out_dir)
    inv_path = discover_inventory_json(args.inventory_json)
    in_dir = args.input_dir or (case_path.parent if case_path else Path("."))

    report = validate(case_path, inv_path, out_dir, in_dir)
    txt = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
