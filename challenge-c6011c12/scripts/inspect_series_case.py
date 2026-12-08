#!/usr/bin/env python3
"""Inspect G01 scientific figure series case (auto-discovering input dir, SVG/raster assets, style, terms). Stdlib/PIL."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

HEX_RE = re.compile(r"#[0-9A-Fa-f]{3,8}\b")
RGB_RE = re.compile(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", re.I)
FONT_ATTR_RE = re.compile(r"font-family\s*:\s*([^;\"'}]+)", re.I)
CSS_COLOR_PROP_RE = re.compile(r"\b(fill|stroke|stop-color)\s*:\s*([^;}\"\']+)", re.I)
SHAPE_TAGS = {"rect", "circle", "ellipse", "polygon", "polyline", "line", "path"}
_FALLBACK_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff",
    "gray": "#808080", "grey": "#808080", "orange": "#ffa500", "purple": "#800080", "navy": "#000080",
    "teal": "#008080", "silver": "#c0c0c0", "steelblue": "#4682b4", "coral": "#ff7f50",
    "crimson": "#dc143c", "forestgreen": "#228b22", "gold": "#ffd700", "indigo": "#4b0082",
}
try:
    from PIL import ImageColor as _IC  # type: ignore
    NAMED_COLORS = {k.lower(): (v if v.startswith("#") else f"#{v[0]:02x}{v[1]:02x}{v[2]:02x}" if isinstance(v, tuple) else v) for k, v in _IC.colormap.items()}
except Exception:
    NAMED_COLORS = dict(_FALLBACK_COLORS)


def strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def has_visible_files(d: Path) -> bool:
    try:
        return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError:
        return False


def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    """Resolve input dir across [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]."""
    if explicit is not None and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit).resolve()
    if case_json is not None and str(case_json).strip():
        cp = Path(case_json)
        if cp.exists() and cp.parent.is_dir():
            return cp.parent.resolve()
    for cand in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")):
        if has_visible_files(cand):
            return cand.resolve()
    return Path(".").resolve()


def resolve_case_inputs(input_dir: Path | str | None = None, case_json: Path | str | None = None) -> tuple[Path, Path | None, dict[str, Any]]:
    in_dir = discover_input_dir(input_dir, case_json)
    cj_path: Path | None = Path(case_json).resolve() if (case_json and str(case_json).strip() and Path(case_json).is_file()) else None
    cj_path = cj_path or next((p.resolve() for n in ("case.json", "input_manifest.json") if (p := in_dir / n).is_file()), None)
    cj_path = cj_path or next((c.resolve() for c in sorted(in_dir.rglob("case.json")) if not any(pt.startswith(".") for pt in c.relative_to(in_dir).parts)), None)
    case_meta: dict[str, Any] = {}
    if cj_path and cj_path.is_file():
        try:
            if isinstance(loaded := json.loads(cj_path.read_text(encoding="utf-8-sig")), dict):
                case_meta = loaded
        except Exception:
            pass
    return in_dir, cj_path, case_meta


def norm_color(val: str) -> str | None:
    s = val.strip().lower()
    if not s or s in ("none", "transparent", "inherit", "currentcolor") or s.startswith("url("):
        return None
    if s in NAMED_COLORS:
        c = NAMED_COLORS[s].lower()
        return c[:7] if len(c) == 9 else c
    if m := RGB_RE.match(s):
        return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, int(m.group(i)))) for i in (1, 2, 3)))
    if s.startswith("#"):
        if len(s) == 4:
            return "#" + "".join(ch * 2 for ch in s[1:])
        return s[:7] if len(s) in (7, 9) else None
    return None


def parse_svg_len(val: str) -> float | None:
    s = (val or "").strip()
    if not s or "%" in s:
        return None
    m = re.match(r"^(\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else None


def find_case_files(case_root: Path, case_meta: dict[str, Any]) -> dict[str, Any]:
    cands = [p for p in sorted(case_root.rglob("*")) if p.is_file() and not any(pt.startswith(".") for pt in p.relative_to(case_root).parts)]
    style_p = next((p for p in cands if p.name.lower() == "style.json"), None)
    amap_p = next((p for p in cands if p.name.lower() in ("assets_map.json", "asset_map.json")), None)
    terms_p = next((p for p in cands if p.name.lower() == "terms.csv"), None)
    task_p = next((p for p in cands if p.name.lower() == "task.md"), None)
    asset_names = {
        m.group(1).lower()
        for m in (re.finditer(r"([A-Za-z0-9_.-]+\.svg)", amap_p.read_text(encoding="utf-8-sig", errors="replace"), re.I) if amap_p else ())
        if not m.group(1).lower().startswith("series_")
    }
    series_svgs, asset_svgs = [], []
    for p in cands:
        if p.suffix.lower() != ".svg":
            continue
        low = p.name.lower()
        if low in asset_names or (any(k in low for k in ("tube", "incubator", "plate_reader", "icon", "asset_")) and not low.startswith("series")):
            asset_svgs.append(p)
        else:
            series_svgs.append(p)
    series_svgs.sort(key=lambda p: p.name.lower())
    return {
        "all_files": cands, "style_path": style_p, "assets_map_path": amap_p,
        "terms_csv_path": terms_p, "task_md_path": task_p,
        "series_svgs": series_svgs, "asset_svgs": asset_svgs,
        "raster_files": [p for p in cands if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")],
    }


def analyze_svg(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    root = ET.fromstring(raw)
    vb_parts = [p for p in re.split(r"[\s,]+", (root.attrib.get("viewBox") or root.attrib.get("viewbox") or "").strip()) if p]
    vb_x, vb_y, w_val, h_val = 0.0, 0.0, None, None
    if len(vb_parts) == 4:
        try:
            vb_x, vb_y, w_val, h_val = (float(vb_parts[i]) for i in range(4))
        except ValueError:
            pass
    w_val = w_val if w_val is not None else parse_svg_len(root.attrib.get("width", ""))
    h_val = h_val if h_val is not None else parse_svg_len(root.attrib.get("height", ""))
    orientation = "portrait" if (w_val and h_val and h_val > w_val) else "landscape"

    shapes = connectors = texts = 0
    colors, fonts, stroke_widths = set(), set(), set()
    for el in root.iter():
        tag = strip_ns(el.tag).lower()
        shapes += int(tag in SHAPE_TAGS)
        connectors += int(tag in ("line", "polyline") or (tag == "path" and ("marker-end" in el.attrib or "arrow" in (el.attrib.get("class", "") + el.attrib.get("id", "")).lower())))
        texts += int(tag == "text")
        for attr in ("fill", "stroke", "stop-color"):
            if c := norm_color(el.attrib.get(attr, "")):
                colors.add(c)
        if ff := el.attrib.get("font-family", "").strip():
            fonts.add(ff)
        if sw := el.attrib.get("stroke-width", "").strip():
            stroke_widths.add(sw)
        for m in re.finditer(r"([a-zA-Z-]+)\s*:\s*([^;]+)", el.attrib.get("style", "")):
            k, v = m.group(1).lower(), m.group(2).strip()
            if k in ("fill", "stroke", "stop-color") and (c := norm_color(v)):
                colors.add(c)
            elif k == "font-family" and v:
                fonts.add(v)
            elif k == "stroke-width" and v:
                stroke_widths.add(v)
    for m in HEX_RE.findall(raw):
        if c := norm_color(m): colors.add(c)
    for m in RGB_RE.finditer(raw):
        if c := norm_color(m.group(0)): colors.add(c)
    for m in CSS_COLOR_PROP_RE.finditer(raw):
        if c := norm_color(m.group(2)): colors.add(c)
    for fm in FONT_ATTR_RE.findall(raw):
        fonts.add(fm.strip())
    return {"file": path.name, "path": str(path), "vb_x": vb_x, "vb_y": vb_y, "width": w_val, "height": h_val, "orientation": orientation, "shape_count": shapes, "connector_count": connectors, "text_count": texts, "colors": sorted(colors), "fonts": sorted(fonts), "stroke_widths": sorted(stroke_widths)}


def read_png_dims(path: Path) -> tuple[int, int] | None:
    try:
        hdr = path.read_bytes()[:24]
        if len(hdr) >= 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n" and hdr[12:16] == b"IHDR":
            return struct.unpack(">II", hdr[16:24])
    except Exception:
        pass
    return None


def parse_terms_csv(path: Path | None) -> list[dict[str, str]]:
    if not path or not path.is_file():
        return []
    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return []
        fn = [c.strip() for c in reader.fieldnames]
        sc = next((c for c in fn if c.lower() in ("source", "old", "from", "raw", "original", "variant", "deprecated")), fn[0])
        dc = next((c for c in fn if c.lower() in ("target", "new", "to", "canonical", "preferred", "standardized", "standard")), fn[min(1, len(fn) - 1)])
        for row in reader:
            sv, tv = str(row.get(sc) or "").strip(), str(row.get(dc) or "").strip()
            if sv and tv:
                rows.append({"from": sv, "to": tv})
    rows.sort(key=lambda r: -len(r["from"]))
    return rows


def detect_renderers() -> dict[str, bool]:
    cairo_ok = False
    try:
        __import__("cairosvg")
        cairo_ok = True
    except Exception:
        pass
    return {"rsvg-convert": shutil.which("rsvg-convert") is not None, "inkscape": shutil.which("inkscape") is not None, "cairosvg": cairo_ok}


def build_evidence(case_root: Path, case_meta: dict[str, Any], discovered: dict[str, Any]) -> list[dict[str, str]]:
    ev: list[dict[str, str]] = []
    for fname in ("case.json", "input_manifest.json", "style.json", "assets_map.json", "terms.csv", "task.md"):
        if cand := next((p for p in discovered["all_files"] if p.name.lower() == fname), None):
            txt = " ".join(cand.read_text(encoding="utf-8-sig", errors="replace").split())[:140]
            if txt:
                ev.append({"element_id": f"E-{len(ev)+1}", "source_document_id": cand.name, "locator": cand.relative_to(case_root).as_posix(), "verbatim_excerpt": txt})
    if not ev and discovered["series_svgs"]:
        p = discovered["series_svgs"][0]
        ev.append({"element_id": "E-1", "source_document_id": p.name, "locator": p.name, "verbatim_excerpt": p.name})
    if not ev and case_meta.get("case_id"):
        ev.append({"element_id": "E-1", "source_document_id": "case.json", "locator": "case_id", "verbatim_excerpt": str(case_meta["case_id"])})
    return ev


def inspect_case(input_dir: Path | str | None = None, case_json: Path | str | None = None) -> dict[str, Any]:
    case_root, cj_path, case_meta = resolve_case_inputs(input_dir, case_json)
    disc = find_case_files(case_root, case_meta)
    svg_infos, parse_errors = [], []
    for p in disc["series_svgs"]:
        try:
            svg_infos.append(analyze_svg(p))
        except Exception as exc:
            parse_errors.append({"file": p.name, "error": str(exc)})
    raster_infos = [{"file": rp.name, "path": str(rp), "dims": list(d) if (d := read_png_dims(rp)) else None} for rp in disc["raster_files"]]
    return {
        "case_id": str(case_meta.get("case_id") or case_root.name), "input_dir": str(case_root),
        "case_json_path": str(cj_path) if cj_path else None,
        "input_mode": "svg_series" if svg_infos else ("raster_only" if raster_infos else "empty"),
        "output_contract": case_meta.get("output_contract") or {}, "series_count": len(svg_infos),
        "series_figures": svg_infos, "svg_parse_errors": parse_errors,
        "asset_svgs": [p.name for p in disc["asset_svgs"]], "raster_files": raster_infos,
        "style_json_path": str(disc["style_path"]) if disc["style_path"] else None,
        "assets_map_path": str(disc["assets_map_path"]) if disc["assets_map_path"] else None,
        "terms_csv_path": str(disc["terms_csv_path"]) if disc["terms_csv_path"] else None,
        "terms_mappings": parse_terms_csv(disc["terms_csv_path"]), "available_renderers": detect_renderers(),
        "evidence_candidates": build_evidence(case_root, case_meta, disc),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect G01 series figure case.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default=""); ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    enc = json.dumps(inspect_case(args.input_dir or None, args.case_json or None), ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True); args.out.write_text(enc + "\n", encoding="utf-8")
    else:
        print(enc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
