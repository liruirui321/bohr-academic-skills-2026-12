#!/usr/bin/env python3
"""
Inspect a G01 scientific figure series case (case.json / input_manifest.json + SVGs, style.json,
assets_map.json, terms.csv). Extracts baseline geometry, orientation, fonts, colors, and
output_contract requirements. Uses Python 3.9+ stdlib only.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


HEX_RE = re.compile(r"#[0-9A-Fa-f]{3,8}\b")
FONT_ATTR_RE = re.compile(r"font-family\s*:\s*([^;\"']+)", re.IGNORECASE)
SHAPE_TAGS = {"rect", "circle", "ellipse", "polygon", "polyline", "line", "path"}


def strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def load_json_if(path: Path | None) -> Any:
    if not path or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def find_case_files(case_root: Path, case_meta: dict[str, Any]) -> dict[str, Any]:
    candidates: list[Path] = []
    for p in sorted(case_root.rglob("*")):
        if p.is_file():
            candidates.append(p)

    # Also honor explicit relative paths inside case_meta
    listed_paths: list[str] = []
    for key in ("files", "series", "inputs"):
        val = case_meta.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    listed_paths.append(item)
                elif isinstance(item, dict) and item.get("path"):
                    listed_paths.append(str(item["path"]))

    style_path = next((p for p in candidates if p.name.lower() == "style.json"), None)
    assets_map_path = next((p for p in candidates if p.name.lower() in ("assets_map.json", "asset_map.json")), None)
    terms_csv_path = next((p for p in candidates if p.name.lower() == "terms.csv"), None)

    assets_map = load_json_if(assets_map_path)
    asset_svg_names: set[str] = set()
    if isinstance(assets_map, dict):
        blob = json.dumps(assets_map, ensure_ascii=False)
        for m in re.finditer(r"([A-Za-z0-9_.-]+\.svg)", blob, re.IGNORECASE):
            name = m.group(1)
            if not name.lower().startswith("series_"):
                asset_svg_names.add(name.lower())

    svg_files = [p for p in candidates if p.suffix.lower() == ".svg"]
    series_svgs: list[Path] = []
    asset_svgs: list[Path] = []
    for p in svg_files:
        low = p.name.lower()
        if low in asset_svg_names or any(k in low for k in ("tube", "incubator", "plate_reader", "icon", "asset_")) and not low.startswith("series"):
            asset_svgs.append(p)
        else:
            series_svgs.append(p)

    # Sort series_a, series_b, series_c cleanly
    series_svgs.sort(key=lambda p: p.name.lower())
    raster_files = [p for p in candidates if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]

    return {
        "style_path": style_path,
        "assets_map_path": assets_map_path,
        "terms_csv_path": terms_csv_path,
        "series_svgs": series_svgs,
        "asset_svgs": asset_svgs,
        "raster_files": raster_files,
        "listed_paths": listed_paths,
    }


def analyze_svg(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    root = ET.fromstring(raw)

    vb = root.attrib.get("viewBox") or root.attrib.get("viewbox") or ""
    width_val: float | None = None
    height_val: float | None = None
    if vb:
        parts = [p for p in re.split(r"[\s,]+", vb.strip()) if p]
        if len(parts) == 4:
            try:
                width_val = float(parts[2])
                height_val = float(parts[3])
            except ValueError:
                pass
    if width_val is None or height_val is None:
        for attr, target in (("width", "w"), ("height", "h")):
            raw_v = root.attrib.get(attr, "")
            m = re.match(r"^\s*(\d+(?:\.\d+)?)", raw_v)
            if m:
                if target == "w":
                    width_val = float(m.group(1))
                else:
                    height_val = float(m.group(1))

    orientation = "landscape"
    if width_val and height_val and height_val > width_val:
        orientation = "portrait"

    shape_count = 0
    text_count = 0
    connector_count = 0
    colors: set[str] = set()
    fonts: set[str] = set()

    for elem in root.iter():
        tag = strip_ns(elem.tag).lower()
        # Exclude markers/defs children from user node shape counts when inside defs
        if tag in SHAPE_TAGS:
            shape_count += 1
        if tag in ("line", "polyline") or (tag == "path" and ("marker-end" in elem.attrib or "arrow" in elem.attrib.get("class", "").lower() or "arrow" in elem.attrib.get("id", "").lower())):
            connector_count += 1
        if tag == "text":
            text_count += 1

        for attr in ("fill", "stroke", "stop-color"):
            val = elem.attrib.get(attr, "").strip()
            if val.startswith("#"):
                colors.add(val.lower())
        ff = elem.attrib.get("font-family", "").strip()
        if ff:
            fonts.add(ff)
        st = elem.attrib.get("style", "")
        if st:
            for hx in HEX_RE.findall(st):
                colors.add(hx.lower())
            for fm in FONT_ATTR_RE.findall(st):
                fonts.add(fm.strip())

    # Capture <style> CSS hexes and font-families too
    for m in HEX_RE.findall(raw):
        colors.add(m.lower())
    for fm in FONT_ATTR_RE.findall(raw):
        fonts.add(fm.strip())

    return {
        "file": path.name,
        "path": str(path),
        "width": width_val,
        "height": height_val,
        "orientation": orientation,
        "shape_count": shape_count,
        "connector_count": connector_count,
        "text_count": text_count,
        "colors": sorted(colors),
        "fonts": sorted(fonts),
    }


def parse_terms_csv(path: Path | None) -> list[dict[str, str]]:
    if not path or not path.is_file():
        return []
    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return []
        fnames = [c.strip() for c in reader.fieldnames]
        src_col = next((c for c in fnames if c.lower() in ("source", "old", "from", "raw", "original", "variant", "deprecated")), fnames[0])
        dst_col = next((c for c in fnames if c.lower() in ("target", "new", "to", "canonical", "preferred", "standardized", "standard")), fnames[1] if len(fnames) > 1 else fnames[0])
        for row in reader:
            s_val = str(row.get(src_col) or "").strip()
            t_val = str(row.get(dst_col) or "").strip()
            if s_val and t_val:
                rows.append({"from": s_val, "to": t_val})
    return rows


def detect_renderers() -> dict[str, bool]:
    cairo_ok = False
    try:
        __import__("cairosvg")
        cairo_ok = True
    except Exception:
        pass
    return {
        "rsvg-convert": shutil.which("rsvg-convert") is not None,
        "inkscape": shutil.which("inkscape") is not None,
        "cairosvg": cairo_ok,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect G01 series figure case.")
    parser.add_argument("--case-json", required=True, type=Path, help="Path to case.json or input_manifest.json.")
    parser.add_argument("--out", type=Path, help="Optional JSON output path.")
    args = parser.parse_args()

    case_path = args.case_json.resolve()
    case_root = case_path.parent
    case_meta = json.loads(case_path.read_text(encoding="utf-8"))

    discovered = find_case_files(case_root, case_meta)
    svg_infos = [analyze_svg(p) for p in discovered["series_svgs"]]
    terms = parse_terms_csv(discovered["terms_csv_path"])

    report = {
        "case_id": case_meta.get("case_id") or case_root.name,
        "input_mode": "svg_series" if svg_infos else "raster_only",
        "output_contract": case_meta.get("output_contract") or {},
        "series_count": len(svg_infos),
        "series_figures": svg_infos,
        "asset_svgs": [p.name for p in discovered["asset_svgs"]],
        "raster_files": [p.name for p in discovered["raster_files"]],
        "style_json_path": str(discovered["style_path"]) if discovered["style_path"] else None,
        "assets_map_path": str(discovered["assets_map_path"]) if discovered["assets_map_path"] else None,
        "terms_csv_path": str(discovered["terms_csv_path"]) if discovered["terms_csv_path"] else None,
        "terms_mappings": terms,
        "available_renderers": detect_renderers(),
    }

    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)
    return 0


if __name__ == "__main__":
    sys.exit(main())
