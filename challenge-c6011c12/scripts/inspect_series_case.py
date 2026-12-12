#!/usr/bin/env python3
"""Inspect G01 series: SVG/CSS/mplstyle/JSON parsing, colorblind & contrast checks, consistency scoring."""

from __future__ import annotations
import argparse, csv, json, math, re, shutil, struct, sys, xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

HEX_RE = re.compile(r"#[0-9A-Fa-f]{3,8}\b")
RGB_RE = re.compile(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", re.I)
FONT_ATTR_RE = re.compile(r"font-family\s*:\s*([^;}]+)", re.I)
CSS_FS_RE = re.compile(r"font-size\s*:\s*([0-9.]+)\s*(?:px|pt)?", re.I)
CSS_SW_RE = re.compile(r"stroke-width\s*:\s*([0-9.]+)\s*(?:px)?", re.I)
CSS_COLOR_PROP_RE = re.compile(r"\b(fill|stroke|stop-color)\s*:\s*([^;}\"\']+)", re.I)
SHAPE_TAGS = {"rect", "circle", "ellipse", "polygon", "polyline", "line", "path"}
OKABE_ITO = {"#0072b2", "#d55e00", "#009e73", "#cc79a7", "#e69f00", "#56b4e9", "#f0e442", "#000000"}
PAUL_TOL = {"#332288", "#88ccee", "#44aa99", "#117733", "#999933", "#ddcc77", "#cc6677", "#882255", "#aa4499"}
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
    try: return d.is_dir() and any(not p.name.startswith(".") for p in d.iterdir())
    except OSError: return False

def discover_input_dir(explicit: Path | str | None = None, case_json: Path | str | None = None) -> Path:
    if explicit is not None and str(explicit).strip() and Path(explicit).is_dir():
        return Path(explicit).resolve()
    if case_json is not None and str(case_json).strip() and Path(case_json).exists() and Path(case_json).parent.is_dir():
        return Path(case_json).parent.resolve()
    return next((c.resolve() for c in (Path("/input"), Path("/app/input"), Path("./input"), Path("./materials"), Path(".")) if has_visible_files(c)), Path(".").resolve())

def safe_load_json(path: Path | None, warnings: list[dict[str, str]] | None = None, expect_dict: bool = False) -> Any:
    if not path or not path.is_file(): return None
    try: data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        if warnings is not None: warnings.append({"file": path.name, "issue": "corrupt_json", "detail": str(exc)})
        return None
    if expect_dict and not isinstance(data, dict):
        if warnings is not None: warnings.append({"file": path.name, "issue": "not_json_object", "detail": f"Expected JSON object, got {type(data).__name__}"})
        return None
    return data

def resolve_case_inputs(input_dir: Path | str | None = None, case_json: Path | str | None = None) -> tuple[Path, Path | None, dict[str, Any]]:
    in_dir = discover_input_dir(input_dir, case_json)
    cj: Path | None = Path(case_json).resolve() if (case_json and str(case_json).strip() and Path(case_json).is_file()) else None
    cj = cj or next((p.resolve() for n in ("case.json", "input_manifest.json") if (p := in_dir / n).is_file()), None)
    cj = cj or next((c.resolve() for c in sorted(in_dir.rglob("case.json")) if not any(pt.startswith(".") for pt in c.relative_to(in_dir).parts)), None)
    loaded = safe_load_json(cj)
    return in_dir, cj, loaded if isinstance(loaded, dict) else {}

def norm_color(val: str) -> str | None:
    s = val.strip().lower()
    if not s or s in ("none", "transparent", "inherit", "currentcolor") or s.startswith("url("): return None
    if s in NAMED_COLORS:
        c = NAMED_COLORS[s].lower(); return c[:7] if len(c) == 9 else c
    if m := RGB_RE.match(s):
        return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, int(m.group(i)))) for i in (1, 2, 3)))
    if s.startswith("#"):
        return "#" + "".join(ch * 2 for ch in s[1:]) if len(s) == 4 else (s[:7] if len(s) in (7, 9) else None)
    return None

def _hex_rgb(hx: str) -> tuple[int, int, int]:
    h = hx.lstrip("#"); return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

def wcag_contrast(h1: str, h2: str) -> float:
    def lum(hx: str) -> float:
        v = [((c / 255.0) / 12.92 if c / 255.0 <= 0.03928 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) for c in _hex_rgb(hx)]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    l1, l2 = lum(h1), lum(h2)
    return round((max(l1, l2) + 0.05) / (min(l1, l2) + 0.05), 2)

def check_colorblind_palette(palette: list[str]) -> dict[str, Any]:
    pal = [c.lower() for c in palette if norm_color(c)]
    def cdist(a: str, b: str) -> float:
        r1, g1, b1 = _hex_rgb(a); r2, g2, b2 = _hex_rgb(b); rm = (r1 + r2) / 2.0
        return math.sqrt((2 + rm / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + (2 + (255 - rm) / 256) * (b1 - b2) ** 2)
    min_pair = round(min((cdist(pal[i], pal[j]) for i in range(len(pal)) for j in range(i + 1, len(pal))), default=999.0), 1)
    return {"palette_size": len(pal), "okabe_ito_matches": sum(1 for c in pal if c in OKABE_ITO), "tol_matches": sum(1 for c in pal if c in PAUL_TOL), "min_perceptual_dist": min_pair, "colorblind_safe": len(pal) <= 1 or min_pair >= 85.0}

def parse_svg_len(val: str) -> float | None:
    s = (val or "").strip()
    if not s or "%" in s: return None
    m = re.match(r"^([+-]?\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else None

def find_case_files(case_root: Path, case_meta: dict[str, Any]) -> dict[str, Any]:
    cands = [p for p in sorted(case_root.rglob("*")) if p.is_file() and not any(pt.startswith(".") for pt in p.relative_to(case_root).parts)]
    style_p = next((p for p in cands if p.name.lower() == "style.json"), None)
    amap_p = next((p for p in cands if p.name.lower() in ("assets_map.json", "asset_map.json")), None)
    terms_p = next((p for p in cands if p.name.lower() == "terms.csv"), None)
    task_p = next((p for p in cands if p.name.lower() == "task.md"), None)
    asset_names = {m.group(1).lower() for m in (re.finditer(r"([A-Za-z0-9_.-]+\.svg)", amap_p.read_text(encoding="utf-8-sig", errors="replace"), re.I) if amap_p else ()) if not m.group(1).lower().startswith("series_")}
    series_svgs, asset_svgs = [], []
    for p in cands:
        if p.suffix.lower() != ".svg": continue
        low = p.name.lower()
        (asset_svgs if (low in asset_names or (any(k in low for k in ("tube", "incubator", "plate_reader", "icon", "asset_")) and not low.startswith("series"))) else series_svgs).append(p)
    series_svgs.sort(key=lambda p: p.name.lower())
    return {"all_files": cands, "style_path": style_p, "assets_map_path": amap_p, "terms_csv_path": terms_p, "task_md_path": task_p, "mplstyle_files": [p for p in cands if p.suffix.lower() == ".mplstyle"], "css_files": [p for p in cands if p.suffix.lower() == ".css"], "series_svgs": series_svgs, "asset_svgs": asset_svgs, "raster_files": [p for p in cands if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]}

def text_role(el: ET.Element) -> str:
    ident = f"{el.attrib.get('id', '')} {el.attrib.get('class', '')}".lower()
    if "title" in ident: return "title"
    if "tick" in ident or "axis" in ident: return "tick"
    if "legend" in ident: return "legend"
    y, fs = parse_svg_len(el.attrib.get("y", "")), parse_svg_len(el.attrib.get("font-size", ""))
    return "title" if ((y is not None and y <= 45) or (fs is not None and fs >= 15.5)) else "label"

def analyze_svg(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    root = ET.fromstring(raw)
    vb_parts = [p for p in re.split(r"[\s,]+", (root.attrib.get("viewBox") or root.attrib.get("viewbox") or "").strip()) if p]
    vb_x, vb_y, w_val, h_val = 0.0, 0.0, None, None
    if len(vb_parts) == 4:
        try: vb_x, vb_y, w_val, h_val = (float(vb_parts[i]) for i in range(4))
        except ValueError: pass
    w_val = w_val if w_val is not None else parse_svg_len(root.attrib.get("width", ""))
    h_val = h_val if h_val is not None else parse_svg_len(root.attrib.get("height", ""))
    orientation = "portrait" if (w_val and h_val and h_val > w_val) else "landscape"
    shapes = connectors = texts = gridlines = 0
    colors, fonts, stroke_widths, markers, xs, ys = set(), set(), set(), [], [], []
    font_sizes: dict[str, set[float]] = {"title": set(), "tick": set(), "legend": set(), "label": set()}

    def walk(el: ET.Element, in_asset: bool) -> None:
        nonlocal shapes, connectors, texts, gridlines
        is_asset = in_asset or ("data-asset-id" in el.attrib)
        tag = strip_ns(el.tag).lower()
        shapes += int(not is_asset and tag in SHAPE_TAGS)
        connectors += int(not is_asset and (tag in ("line", "polyline") or (tag == "path" and ("marker-end" in el.attrib or "arrow" in (el.attrib.get("class", "") + el.attrib.get("id", "")).lower()))))
        texts += int(tag == "text")
        ident = f"{el.attrib.get('id', '')} {el.attrib.get('class', '')}".lower()
        if not is_asset and tag in SHAPE_TAGS and ident not in ("bg", "background", "canvas", "canvas_bg"):
            for ax_k, aw_k, lst in (("x", "width", xs), ("y", "height", ys)):
                if (av := parse_svg_len(el.attrib.get(ax_k, ""))) is not None:
                    lst.append(av)
                    if (aw := parse_svg_len(el.attrib.get(aw_k, ""))) is not None and not (w_val and aw >= w_val * 0.85): lst.append(av + aw)
        if tag in ("line", "path") and ("grid" in ident or "dasharray" in (el.attrib.get("stroke-dasharray", "") + el.attrib.get("style", ""))): gridlines += 1
        if tag == "marker": markers.append(el.attrib.get("id", "marker"))
        if tag == "style" and (stxt := "".join(el.itertext()).strip()):
            for fm in FONT_ATTR_RE.findall(stxt): fonts.add(fm.strip().strip("\"'"))
            for cm in CSS_COLOR_PROP_RE.finditer(stxt):
                if c := norm_color(cm.group(2)): colors.add(c)
            for fsm in CSS_FS_RE.findall(stxt): font_sizes["label"].add(float(fsm))
            for swm in CSS_SW_RE.findall(stxt): stroke_widths.add(swm)
        for attr in ("fill", "stroke", "stop-color"):
            if c := norm_color(el.attrib.get(attr, "")): colors.add(c)
        if ff := el.attrib.get("font-family", "").strip(): fonts.add(ff)
        if not is_asset and (sw := el.attrib.get("stroke-width", "").strip()): stroke_widths.add(sw)
        if not is_asset and tag in ("text", "tspan") and (fs := parse_svg_len(el.attrib.get("font-size", ""))): font_sizes[text_role(el)].add(fs)
        for m in re.finditer(r"([a-zA-Z-]+)\s*:\s*([^;]+)", el.attrib.get("style", "")):
            k, v = m.group(1).lower(), m.group(2).strip()
            if k in ("fill", "stroke", "stop-color") and (c := norm_color(v)): colors.add(c)
            elif k == "font-family" and v: fonts.add(v)
            elif not is_asset and k == "stroke-width" and v: stroke_widths.add(v)
            elif not is_asset and k == "font-size" and tag in ("text", "tspan") and (fs := parse_svg_len(v)): font_sizes[text_role(el)].add(fs)
        for ch in el: walk(ch, is_asset)

    walk(root, False)
    for m in HEX_RE.findall(raw):
        if c := norm_color(m): colors.add(c)
    for m in RGB_RE.finditer(raw):
        if c := norm_color(m.group(0)): colors.add(c)
    margins = [round(min(xs) - vb_x, 1), round(min(ys) - vb_y, 1), round((vb_x + w_val) - max(xs), 1), round((vb_y + h_val) - max(ys), 1)] if (xs and ys and w_val and h_val) else None
    return {
        "file": path.name, "path": str(path), "vb_x": vb_x, "vb_y": vb_y, "width": w_val, "height": h_val,
        "aspect_ratio": round(w_val / h_val, 3) if (w_val and h_val) else None, "margins": margins, "orientation": orientation,
        "shape_count": shapes, "connector_count": connectors, "text_count": texts, "gridline_count": gridlines,
        "markers": markers, "colors": sorted(colors), "fonts": sorted(fonts), "stroke_widths": sorted(stroke_widths),
        "font_sizes": {k: sorted(v) for k, v in font_sizes.items() if v},
    }

def compute_series_consistency(svg_infos: list[dict[str, Any]], allowed_palette: set[str] | None = None) -> dict[str, Any]:
    if not svg_infos: return {"overall_score": 0.0, "font_uniform": False, "palette_compliant": False, "stroke_uniform": False, "disparities": ["no_figures"]}
    all_fonts = {f.lower() for s in svg_infos for f in s.get("fonts", [])}
    all_sw = {sw for s in svg_infos for sw in s.get("stroke_widths", [])}
    off_pal = sorted({c for s in svg_infos for c in s.get("colors", []) if allowed_palette and c.lower() not in allowed_palette})
    role_sizes = {r: {sz for s in svg_infos for sz in s.get("font_sizes", {}).get(r, [])} for r in ("title", "tick", "legend", "label")}
    size_drift = {r: sorted(v) for r, v in role_sizes.items() if len(v) > 1}
    disparities = []
    if len(all_fonts) > 1: disparities.append(f"font_family_drift:{sorted(all_fonts)}")
    if size_drift: disparities.append(f"font_size_drift:{size_drift}")
    if off_pal: disparities.append(f"off_palette:{off_pal}")
    if len(all_sw) > 1: disparities.append(f"stroke_width_drift:{sorted(all_sw)}")
    score = 100.0 - (25.0 if len(all_fonts) > 1 else 0.0) - (15.0 if size_drift else 0.0) - (30.0 if off_pal else 0.0) - (15.0 if len(all_sw) > 1 else 0.0)
    return {"overall_score": max(0.0, round(score, 1)), "font_uniform": len(all_fonts) <= 1, "font_size_uniform": not size_drift, "palette_compliant": not off_pal, "stroke_uniform": len(all_sw) <= 1, "disparities": disparities}

def read_png_dims(path: Path) -> tuple[int, int] | None:
    try:
        hdr = path.read_bytes()[:24]
        if len(hdr) >= 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n" and hdr[12:16] == b"IHDR": return struct.unpack(">II", hdr[16:24])
    except Exception: pass
    return None

def term_pattern(term: str) -> str:
    esc = re.escape(term)
    pre = r"(?<![A-Za-z0-9_])" if re.match(r"^[A-Za-z0-9_]", term) else ""
    suf = r"(?![A-Za-z0-9_])" if re.search(r"[A-Za-z0-9_]$", term) else ""
    return f"{pre}{esc}{suf}"

def parse_terms_csv(path: Path | None) -> list[dict[str, str]]:
    if not path or not path.is_file(): return []
    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames: return []
        fn = [c.strip() for c in reader.fieldnames]
        sc = next((c for c in fn if c.lower() in ("source", "old", "from", "raw", "original", "variant", "deprecated")), fn[0])
        dc = next((c for c in fn if c.lower() in ("target", "new", "to", "canonical", "preferred", "standardized", "standard")), fn[min(1, len(fn) - 1)])
        for row in reader:
            sv, tv = str(row.get(sc) or "").strip(), str(row.get(dc) or "").strip()
            if sv and tv: rows.append({"from": sv, "to": tv})
    rows.sort(key=lambda r: -len(r["from"]))
    return rows

def detect_renderers() -> dict[str, bool]:
    cairo_ok = False
    try: __import__("cairosvg"); cairo_ok = True
    except Exception: pass
    return {"rsvg-convert": shutil.which("rsvg-convert") is not None, "inkscape": shutil.which("inkscape") is not None, "cairosvg": cairo_ok}

def build_evidence(case_root: Path, case_meta: dict[str, Any], discovered: dict[str, Any]) -> list[dict[str, str]]:
    ev: list[dict[str, str]] = []
    for fname in ("case.json", "input_manifest.json", "style.json", "assets_map.json", "terms.csv", "task.md"):
        if cand := next((p for p in discovered["all_files"] if p.name.lower() == fname), None):
            if txt := " ".join(cand.read_text(encoding="utf-8-sig", errors="replace").split())[:140]:
                ev.append({"element_id": f"E-{len(ev)+1}", "source_document_id": cand.name, "locator": cand.relative_to(case_root).as_posix(), "verbatim_excerpt": txt})
    if not ev and discovered["series_svgs"]:
        p = discovered["series_svgs"][0]; ev.append({"element_id": "E-1", "source_document_id": p.name, "locator": p.name, "verbatim_excerpt": p.name})
    if not ev and case_meta.get("case_id"):
        ev.append({"element_id": "E-1", "source_document_id": "case.json", "locator": "case_id", "verbatim_excerpt": str(case_meta["case_id"])})
    return ev

def inspect_case(input_dir: Path | str | None = None, case_json: Path | str | None = None) -> dict[str, Any]:
    case_root, cj_path, case_meta = resolve_case_inputs(input_dir, case_json)
    disc = find_case_files(case_root, case_meta)
    warnings: list[dict[str, str]] = []
    if cj_path and not case_meta: warnings.append({"file": cj_path.name, "issue": "corrupt_json", "detail": "Failed to parse case manifest"})
    style_raw = safe_load_json(disc["style_path"], warnings, expect_dict=True); safe_load_json(disc["assets_map_path"], warnings, expect_dict=True)
    svg_infos, parse_errors = [], []
    for p in disc["series_svgs"]:
        try: svg_infos.append(analyze_svg(p))
        except Exception as exc: parse_errors.append({"file": p.name, "error": str(exc)})
    pal = style_raw.get("palette", []) if isinstance(style_raw, dict) else []
    cons = compute_series_consistency(svg_infos, {c.lower() for c in pal} | {"#ffffff", "#000000"} if pal else None)
    raster_infos = [{"file": rp.name, "path": str(rp), "dims": list(d) if (d := read_png_dims(rp)) else None} for rp in disc["raster_files"]]
    return {
        "case_id": str(case_meta.get("case_id") or case_root.name), "input_dir": str(case_root), "case_json_path": str(cj_path) if cj_path else None,
        "input_mode": "svg_series" if svg_infos else ("raster_only" if raster_infos else "empty"), "output_contract": case_meta.get("output_contract") or {},
        "series_count": len(svg_infos), "series_figures": svg_infos, "svg_parse_errors": parse_errors, "parse_warnings": warnings,
        "consistency_before": cons, "asset_svgs": [p.name for p in disc["asset_svgs"]], "raster_files": raster_infos,
        "style_json_path": str(disc["style_path"]) if disc["style_path"] else None, "assets_map_path": str(disc["assets_map_path"]) if disc["assets_map_path"] else None,
        "terms_csv_path": str(disc["terms_csv_path"]) if disc["terms_csv_path"] else None, "terms_mappings": parse_terms_csv(disc["terms_csv_path"]),
        "available_renderers": detect_renderers(), "evidence_candidates": build_evidence(case_root, case_meta, disc),
    }

def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect G01 series figure case.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default=""); ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    enc = json.dumps(inspect_case(args.input_dir or None, args.case_json or None), ensure_ascii=False, indent=2)
    if args.out: args.out.parent.mkdir(parents=True, exist_ok=True); args.out.write_text(enc + "\n", encoding="utf-8")
    else: print(enc)
    return 0

if __name__ == "__main__":
    sys.exit(main())
