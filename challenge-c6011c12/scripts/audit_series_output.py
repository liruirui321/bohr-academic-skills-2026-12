#!/usr/bin/env python3
"""
10-point deterministic QA auditor for G01 (challenge-c6011c12).
Verifies result.json & output_contract fields, SVG XML validity, 1:1 base node/connector preservation,
orientation stability, cross-series font & palette consistency, embedded assets_map icons,
terms.csv application, reusable unified_style_config.json, and PNG magic header.
Uses Python 3.9+ stdlib only.
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_series_case as isc  # noqa: E402


def count_base_nodes(svg_path: Path) -> tuple[int, int]:
    """Count shape nodes and connectors excluding injected reused-asset groups."""
    root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    shapes = 0
    connectors = 0

    def walk(node: ET.Element, in_asset: bool) -> None:
        nonlocal shapes, connectors
        is_asset_grp = in_asset or ("data-asset-id" in node.attrib)
        tag = isc.strip_ns(node.tag).lower()
        if not is_asset_grp:
            if tag in isc.SHAPE_TAGS:
                shapes += 1
            if tag in ("line", "polyline") or (tag == "path" and ("marker-end" in node.attrib or "arrow" in node.attrib.get("id", "").lower())):
                connectors += 1
        for child in node:
            walk(child, is_asset_grp)

    walk(root, False)
    return shapes, connectors


def audit_output(case_json_path: Path, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_meta = json.loads(case_json_path.read_text(encoding="utf-8"))
    case_root = case_json_path.parent
    discovered = isc.find_case_files(case_root, case_meta)

    res_path = out_dir / "result.json"
    if not res_path.is_file():
        return {"valid": False, "checks_run": 1, "errors": ["Missing /app/output/result.json"], "warnings": []}

    try:
        res = json.loads(res_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"valid": False, "checks_run": 2, "errors": [f"Invalid result.json: {exc}"], "warnings": []}

    # Check 1: case_id & output_contract
    expected_cid = case_meta.get("case_id")
    if expected_cid and res.get("case_id") != expected_cid:
        errors.append(f"result.json case_id mismatch: {res.get('case_id')!r} != {expected_cid!r}")

    contract = case_meta.get("output_contract") or {}
    if isinstance(contract, dict):
        for k, spec in contract.items():
            req = spec.get("required", True) if isinstance(spec, dict) else True
            if req and k not in res:
                errors.append(f"Missing required output_contract key '{k}' in result.json")
            val = res.get(k)
            if isinstance(val, str) and (spec.get("type") == "path" if isinstance(spec, dict) else True):
                if not (out_dir / val).exists():
                    errors.append(f"Missing output file for contract key '{k}': {val}")

    # Check 2: reusable style config
    cfg_rel = res.get("style_config") or "unified_style_config.json"
    cfg_path = out_dir / cfg_rel
    if not cfg_path.is_file():
        errors.append(f"Missing reusable style config: {cfg_rel}")
        allowed_palette: set[str] = set()
        expected_font = ""
    else:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        allowed_palette = {c.lower() for c in cfg.get("palette", [])}
        allowed_palette.update({str(cfg.get("stroke_color", "")).lower(), str(cfg.get("text_color", "")).lower(), str(cfg.get("background_color", "")).lower(), "#ffffff", "#fff"})
        expected_font = str(cfg.get("font_family") or "").strip().lower()

    # Check 3-8: Inspect all unified SVG figures vs input baseline
    figs = res.get("unified_figures") or []
    if not figs:
        errors.append("result.json unified_figures is empty")

    in_by_name = {p.name: p for p in discovered["series_svgs"]}
    terms = isc.parse_terms_csv(discovered["terms_csv_path"])
    series_fonts: set[str] = set()

    for fig in figs:
        svg_rel = fig.get("svg_path")
        if not svg_rel or not (out_dir / svg_rel).is_file():
            errors.append(f"Missing unified SVG file: {svg_rel}")
            continue
        out_svg = out_dir / svg_rel
        # XML validity + geometry
        try:
            out_info = isc.analyze_svg(out_svg)
        except Exception as exc:
            errors.append(f"Invalid SVG XML in {svg_rel}: {exc}")
            continue

        src_name = fig.get("source_file") or out_svg.name
        if src_name in in_by_name:
            in_info = isc.analyze_svg(in_by_name[src_name])
            in_shapes, in_conn = count_base_nodes(in_by_name[src_name])
            out_shapes, out_conn = count_base_nodes(out_svg)
            if out_shapes < in_shapes:
                errors.append(f"Dropped nodes in {svg_rel}: base shapes {out_shapes} < input {in_shapes}")
            if out_conn < in_conn:
                errors.append(f"Dropped connectors in {svg_rel}: connectors {out_conn} < input {in_conn}")
            if out_info["orientation"] != in_info["orientation"]:
                errors.append(f"Orientation flipped in {svg_rel}: {out_info['orientation']} != {in_info['orientation']}")

        # Font consistency across series
        for fnt in out_info["fonts"]:
            series_fonts.add(fnt.lower())
        if expected_font and expected_font not in {f.lower() for f in out_info["fonts"]}:
            errors.append(f"Expected unified font_family '{expected_font}' missing in {svg_rel}")

        # Off-palette color check
        if allowed_palette:
            off = [c for c in out_info["colors"] if c.lower() not in allowed_palette]
            if off:
                errors.append(f"Off-palette color(s) found in {svg_rel}: {off}")

        # terms.csv application check
        if terms:
            raw_svg = out_svg.read_text(encoding="utf-8", errors="replace")
            for m in terms:
                if m["from"] != m["to"] and m["from"] in raw_svg:
                    errors.append(f"Unapplied terms.csv label in {svg_rel}: '{m['from']}' should be '{m['to']}'")

        # Check 9: PNG magic header if PNG provided
        png_rel = fig.get("png_path")
        if png_rel:
            png_p = out_dir / png_rel
            if not png_p.is_file() or png_p.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
                errors.append(f"Corrupt or missing PNG preview: {png_rel}")

    if len(series_fonts) > 1:
        errors.append(f"Inconsistent font families across series: {sorted(series_fonts)}")

    # Check 10: assets_map.json icons embedded
    if discovered["assets_map_path"] and discovered["asset_svgs"]:
        all_svg_text = "\n".join(
            (out_dir / f["svg_path"]).read_text(encoding="utf-8", errors="replace")
            for f in figs
            if f.get("svg_path") and (out_dir / f["svg_path"]).is_file()
        )
        raw_map = json.loads(discovered["assets_map_path"].read_text(encoding="utf-8"))
        blob = json.dumps(raw_map, ensure_ascii=False)
        for ap in discovered["asset_svgs"]:
            if ap.name in blob and ap.name not in all_svg_text:
                errors.append(f"Required asset icon '{ap.name}' from assets_map.json not embedded in output SVGs")

    return {
        "valid": len(errors) == 0,
        "checks_run": 10,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit G01 series figure deliverables.")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    report = audit_output(args.case_json, args.out_dir)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
