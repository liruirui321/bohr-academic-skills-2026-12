#!/usr/bin/env python3
"""Deterministic SVG/CSS/mplstyle series style unifier, asset embedder, and terminology harmonizer for G01."""

from __future__ import annotations
import argparse, copy, json, re, shutil, subprocess, sys, xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path: sys.path.insert(0, str(SCRIPT_DIR))
import inspect_series_case as isc  # noqa: E402

DEFAULT_PALETTE = ["#0072b2", "#d55e00", "#009e73", "#cc79a7", "#e69f00", "#56b4e9"]
LIGHT_NEUTRALS = {"#ffffff", "#eeeeee", "#f8fafc", "#f9fafb", "#fafafa", "#f3f4f6", "#f1f5f9", "#f5f5f5"}
DARK_NEUTRALS = {"#000000", "#111111", "#111827", "#1e293b", "#0f172a", "#222222", "#333333", "#444444", "#1f2937"}
STYLE_PROP_RE = re.compile(r"([a-zA-Z-]+)\s*:\s*([^;]+)")

def _parse_mpl_css_hints(mpl_files: list[Path], css_files: list[Path]) -> dict[str, Any]:
    hints: dict[str, Any] = {}
    for mp in mpl_files:
        for ln in mp.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            s = ln.split("#", 1)[0].strip()
            if ":" not in s: continue
            k, v = [x.strip() for x in s.split(":", 1)]
            if k == "font.family": hints.setdefault("font_family", v)
            elif k == "font.size": hints.setdefault("font_size", v)
            elif k == "lines.linewidth": hints.setdefault("stroke_width", v)
            elif k == "axes.prop_cycle" and (cols := [c for hx in isc.HEX_RE.findall(v) if (c := isc.norm_color(hx))]): hints.setdefault("palette", cols)
    for cp in css_files:
        txt = cp.read_text(encoding="utf-8-sig", errors="replace")
        if fm := isc.FONT_ATTR_RE.search(txt): hints.setdefault("font_family", fm.group(1).strip())
        if cols := [c for hx in isc.HEX_RE.findall(txt) if (c := isc.norm_color(hx)) and c not in LIGHT_NEUTRALS and c not in DARK_NEUTRALS]: hints.setdefault("palette", cols)
    return hints

def extract_style_tokens(style_path: Path | None, mpl_files: list[Path], css_files: list[Path], warnings: list[dict[str, str]]) -> dict[str, Any]:
    raw_loaded = isc.safe_load_json(style_path, warnings, expect_dict=True)
    raw = raw_loaded if isinstance(raw_loaded, dict) else {}
    hints = _parse_mpl_css_hints(mpl_files, css_files)
    palette: list[str] = []

    def push_color(val: Any) -> None:
        if isinstance(val, str):
            if (hx := isc.norm_color(val)) and hx not in palette and hx not in LIGHT_NEUTRALS and hx not in DARK_NEUTRALS: palette.append(hx)
        elif isinstance(val, list):
            for x in val: push_color(x)
        elif isinstance(val, dict):
            for k, v in val.items():
                if k.lower() not in ("background", "bg", "bg_color", "text", "text_color", "stroke", "stroke_color", "stroke_default", "border", "border_color", "ink"): push_color(v)

    for k in ("palette", "colors", "accents", "series_colors", "primary", "secondary", "accent", "node_fill"):
        if k in raw: push_color(raw[k])
    if not palette and hints.get("palette"): push_color(hints["palette"])
    palette = palette or list(DEFAULT_PALETTE)
    font_family = str(raw.get("font_family") or (raw.get("font") if isinstance(raw.get("font"), str) else None) or (raw.get("typography", {}).get("font_family") if isinstance(raw.get("typography"), dict) else None) or hints.get("font_family") or "Arial, Helvetica, sans-serif")
    base_fs = isc.parse_svg_len(str(raw.get("font_size") or hints.get("font_size") or "13")) or 13.0
    bg_col = isc.norm_color(str(raw.get("background") or raw.get("bg_color") or "#ffffff")) or "#ffffff"
    txt_col = isc.norm_color(str(raw.get("text_color") or raw.get("ink") or "#1e293b")) or "#1e293b"
    if isc.wcag_contrast(txt_col, bg_col) < 4.5: txt_col = "#111827" if isc.wcag_contrast("#111827", bg_col) >= 4.5 else "#ffffff"
    return {
        "schema": "g01-unified-style-config/v3", "palette": palette, "primary_color": palette[0],
        "secondary_color": palette[1] if len(palette) > 1 else palette[0],
        "stroke_color": isc.norm_color(str(raw.get("stroke") or raw.get("stroke_color") or raw.get("border_color") or "#1e293b")) or "#1e293b",
        "text_color": txt_col, "background_color": bg_col, "font_family": font_family,
        "font_size": str(int(base_fs) if base_fs.is_integer() else base_fs),
        "font_scale": {"title": str(raw.get("title_size") or int(round(base_fs * 1.25))), "label": str(int(base_fs) if base_fs.is_integer() else base_fs), "tick": str(raw.get("tick_size") or max(10, int(round(base_fs * 0.85)))), "legend": str(raw.get("legend_size") or max(10, int(round(base_fs * 0.85))))},
        "stroke_width": str(raw.get("stroke_width") or hints.get("stroke_width") or "2"), "corner_radius": str(raw.get("corner_radius") or raw.get("rx") or "8"),
        "gridline_dash": str(raw.get("gridline_dash") or "3,3"), "colorblind_audit": isc.check_colorblind_palette(palette),
        "text_bg_contrast": isc.wcag_contrast(txt_col, bg_col), "raw_source_tokens": raw,
    }

def collect_color_map(series_svgs: list[Path], tokens: dict[str, Any]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    counts: dict[str, int] = {}
    for p in series_svgs:
        try:
            for c in isc.analyze_svg(p)["colors"]:
                if c not in LIGHT_NEUTRALS and c not in DARK_NEUTRALS: counts[c] = counts.get(c, 0) + 1
        except Exception: continue
    pal, cmap, sem = tokens["palette"], {}, []
    for i, (src_c, cnt) in enumerate(counts.items()):
        dst_c = src_c if src_c in pal else pal[i % len(pal)]
        cmap[src_c] = dst_c
        sem.append({"source_hex": src_c, "target_hex": dst_c, "occurrences": cnt, "contrast_vs_bg": isc.wcag_contrast(dst_c, tokens["background_color"])})
    cmap.update({ln: tokens["background_color"] for ln in LIGHT_NEUTRALS})
    cmap.update({dn: tokens["stroke_color"] for dn in DARK_NEUTRALS})
    return cmap, sem

def rewrite_inline_style(style_str: str, cmap: dict[str, str], tokens: dict[str, Any], is_text: bool, target_fs: str | None = None) -> str:
    pairs = STYLE_PROP_RE.findall(style_str)
    if not pairs: return style_str
    props = {k.strip().lower(): v.strip() for k, v in pairs}
    if "font-family" in props or is_text: props["font-family"] = tokens["font_family"]
    if is_text and target_fs and "font-size" in props: props["font-size"] = f"{target_fs}px"
    if "fill" in props and (c := isc.norm_color(props["fill"])): props["fill"] = tokens["text_color"] if is_text else cmap.get(c, tokens["primary_color"])
    if "stroke" in props and isc.norm_color(props["stroke"]): props["stroke"] = tokens["stroke_color"]
    if "stroke-width" in props and not is_text: props["stroke-width"] = str(tokens["stroke_width"])
    return "; ".join(f"{k}: {v}" for k, v in props.items())

def rewrite_css_style_block(txt: str, cmap: dict[str, str], tokens: dict[str, Any]) -> str:
    txt = isc.FONT_ATTR_RE.sub(f"font-family: {tokens['font_family']}", txt)
    txt = isc.CSS_FS_RE.sub(f"font-size: {tokens['font_size']}px", txt)
    txt = isc.CSS_SW_RE.sub(f"stroke-width: {tokens['stroke_width']}", txt)
    def repl(m: re.Match[str]) -> str:
        prop, val = m.group(1), m.group(2).strip()
        if c := isc.norm_color(val): return f"{prop}: {tokens['stroke_color'] if prop.lower() == 'stroke' else cmap.get(c, tokens['primary_color'])}"
        return m.group(0)
    return isc.CSS_COLOR_PROP_RE.sub(repl, txt)

def apply_terms_to_element(elem: ET.Element, terms: list[dict[str, str]]) -> int:
    active = sorted((m for m in terms if m["from"] != m["to"]), key=lambda m: -len(m["from"]))
    if not active: return 0
    lookup = {m["from"]: m["to"] for m in active}
    pat = re.compile("|".join(isc.term_pattern(m["from"]) for m in active))
    count = 0
    for node in elem.iter():
        if isc.strip_ns(node.tag).lower() in ("text", "tspan"):
            for attr in ("text", "tail"):
                if val := getattr(node, attr):
                    nv, n_sub = pat.subn(lambda m: lookup[m.group(0)], val)
                    if n_sub: setattr(node, attr, nv); count += n_sub
    return count

def parse_assets_instructions(assets_map_path: Path | None, asset_svgs: list[Path], series_name: str, warnings: list[dict[str, str]]) -> tuple[list[dict[str, Any]], list[str]]:
    raw = isc.safe_load_json(assets_map_path, warnings, expect_dict=True)
    if not isinstance(raw, dict): return [], []
    by_name, items, missing = {p.name.lower(): p for p in asset_svgs}, [], []
    def check_entry(aid: str, raw_file: Any, target: str, idx: int) -> None:
        if not isinstance(raw_file, str) or not raw_file.strip(): return
        bname = Path(raw_file).name
        if af := by_name.get(bname.lower()): items.append({"asset_id": aid, "file": af, "target": target, "index": idx})
        elif bname not in missing: missing.append(bname)
    seq = next((raw[k] for k in ("mappings", "assets", "items", "bindings") if isinstance(raw.get(k), list)), None)
    if seq is not None:
        for idx, entry in enumerate(seq):
            if not isinstance(entry, dict): continue
            fig = str(entry.get("figure") or entry.get("series") or "").lower()
            if fig and Path(fig).name.lower() != series_name.lower() and Path(fig).stem.lower() != Path(series_name).stem.lower(): continue
            raw_f = entry.get("asset") or entry.get("file") or entry.get("icon") or entry.get("svg")
            tgt = str(entry.get("target_id") or entry.get("target") or entry.get("stage") or entry.get("node") or entry.get("label") or "")
            check_entry(str(entry.get("id") or entry.get("asset_id") or (Path(raw_f).stem if isinstance(raw_f, str) else f"asset_{idx}")), raw_f, tgt, idx)
    else:
        for idx, (k, v) in enumerate(raw.items()):
            if isinstance(v, str) and v.lower().endswith(".svg"): check_entry(k, v, k, idx)
            elif isinstance(v, dict):
                fig = str(v.get("figure") or "").lower()
                if fig and Path(fig).name.lower() != series_name.lower() and Path(fig).stem.lower() != Path(series_name).stem.lower(): continue
                check_entry(k, v.get("file") or v.get("asset") or v.get("svg") or f"{k}.svg", str(v.get("target_id") or v.get("target") or v.get("stage") or k), idx)
    return items, missing

def _is_bg_rect(r: ET.Element, fig_w: float, fig_h: float) -> bool:
    rid = (r.attrib.get("id") or "").lower()
    if rid in ("bg", "background", "canvas", "canvas_bg") or rid.startswith(("bg_", "bg-")): return True
    rw, rh = isc.parse_svg_len(r.attrib.get("width", "")), isc.parse_svg_len(r.attrib.get("height", ""))
    return (rw is None or rh is None) or (rw >= fig_w * 0.85 and rh >= fig_h * 0.85)

def embed_asset_icons(root: ET.Element, asset_items: list[dict[str, Any]], cmap: dict[str, str], tokens: dict[str, Any], info: dict[str, Any], uncertainties: list[dict[str, Any]]) -> list[str]:
    embedded_ids: list[str] = []
    if not asset_items: return embedded_ids
    vb_x, vb_y, fig_w, fig_h = info.get("vb_x", 0.0), info.get("vb_y", 0.0), info.get("width") or 800.0, info.get("height") or 400.0
    rects = [e for e in root.iter() if isc.strip_ns(e.tag).lower() == "rect" and not _is_bg_rect(e, fig_w, fig_h)]
    groups, texts = [e for e in root.iter() if isc.strip_ns(e.tag).lower() == "g"], [e for e in root.iter() if isc.strip_ns(e.tag).lower() == "text"]
    pal_set = {c.lower() for c in tokens["palette"]} | LIGHT_NEUTRALS | DARK_NEUTRALS | {tokens["stroke_color"].lower(), tokens["text_color"].lower(), tokens["background_color"].lower()}
    for idx, item in enumerate(asset_items):
        af, aid, target = item["file"], item["asset_id"], item["target"].lower()
        if any(e.attrib.get("data-asset-id") == aid for e in root.iter()): embedded_ids.append(aid); continue
        try: icon_root = ET.fromstring(af.read_text(encoding="utf-8-sig", errors="replace"))
        except Exception as exc: uncertainties.append({"issue_type": "corrupt_asset_svg", "file": af.name, "detail": str(exc)}); continue
        vb = (icon_root.attrib.get("viewBox") or icon_root.attrib.get("viewbox") or "").split()
        iw = max(1.0, float(vb[2])) if len(vb) == 4 else (isc.parse_svg_len(icon_root.attrib.get("width", "")) or 64.0)
        ih = max(1.0, float(vb[3])) if len(vb) == 4 else (isc.parse_svg_len(icon_root.attrib.get("height", "")) or 64.0)
        target_px = 24.0; scale = target_px / max(iw, ih)
        ax, ay = vb_x + 16.0 + idx * 36.0, vb_y + 16.0
        matched_rect = next((r for r in rects if target and (target in (r.attrib.get("id") or "").lower() or (r.attrib.get("id") or "").lower() in target)), None)
        if matched_rect is None:
            for g in groups:
                gid = (g.attrib.get("id") or "").lower()
                if target and (target in gid or gid in target) and (mr := next((e for e in g.iter() if isc.strip_ns(e.tag).lower() == "rect" and not _is_bg_rect(e, fig_w, fig_h)), None)) is not None:
                    matched_rect = mr; break
        if matched_rect is None and idx < len(rects): matched_rect = rects[idx]
        if matched_rect is not None:
            rx, ry = isc.parse_svg_len(matched_rect.attrib.get("x", "")) or 0.0, isc.parse_svg_len(matched_rect.attrib.get("y", "")) or 0.0
            rw, rh = isc.parse_svg_len(matched_rect.attrib.get("width", "")) or 120.0, isc.parse_svg_len(matched_rect.attrib.get("height", "")) or 60.0
            ax, ay = rx + max(4.0, rw - target_px - 6.0), ry + max(4.0, (rh - target_px) / 2.0)
        elif idx < len(texts): ax, ay = (isc.parse_svg_len(texts[idx].attrib.get("x", "")) or ax), (isc.parse_svg_len(texts[idx].attrib.get("y", "")) or ay) + 6.0
        ax = max(vb_x + 2.0, min(vb_x + max(2.0, fig_w - target_px - 2.0), ax))
        ay = max(vb_y + 2.0, min(vb_y + max(2.0, fig_h - target_px - 2.0), ay))
        grp = ET.Element("g", {"id": f"embedded-asset-{aid}", "class": "reused-asset", "data-asset-id": aid, "data-asset-file": af.name, "transform": f"translate({ax:.1f}, {ay:.1f}) scale({scale:.4f})"})
        for child in list(icon_root):
            if isc.strip_ns(child.tag).lower() in ("defs", "title", "desc"): continue
            cloned = copy.deepcopy(child)
            for node in cloned.iter():
                node.tag = isc.strip_ns(node.tag)
                if isc.norm_color(node.attrib.get("stroke", "")): node.attrib["stroke"] = tokens["stroke_color"]
                if fc := isc.norm_color(node.attrib.get("fill", "")):
                    node.attrib["fill"] = tokens["background_color"] if fc in LIGHT_NEUTRALS else (tokens["stroke_color"] if fc in DARK_NEUTRALS else (fc if fc in pal_set else cmap.get(fc, tokens["secondary_color"])))
                if "style" in node.attrib: node.attrib["style"] = rewrite_inline_style(node.attrib["style"], cmap, tokens, False)
            grp.append(cloned)
        root.append(grp); embedded_ids.append(aid)
    return embedded_ids

def unify_svg(svg_path: Path, out_svg: Path, cmap: dict[str, str], tokens: dict[str, Any], terms: list[dict[str, str]], asset_items: list[dict[str, Any]], uncertainties: list[dict[str, Any]]) -> dict[str, Any]:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.fromstring(svg_path.read_text(encoding="utf-8-sig", errors="replace"))
    root.attrib["font-family"] = tokens["font_family"]
    info = isc.analyze_svg(svg_path)
    fig_w, fig_h, fscale = info["width"] or 800.0, info["height"] or 400.0, tokens["font_scale"]
    for elem in root.iter():
        tag = isc.strip_ns(elem.tag).lower()
        is_text = tag in ("text", "tspan")
        t_fs = fscale.get(isc.text_role(elem), tokens["font_size"]) if is_text else None
        ident = f"{elem.attrib.get('id', '')} {elem.attrib.get('class', '')}".lower()
        is_grid = tag in ("line", "path") and ("grid" in ident or "dasharray" in (elem.attrib.get("stroke-dasharray", "") + elem.attrib.get("style", "")))
        if is_text:
            elem.attrib["font-family"] = tokens["font_family"]
            if tag == "text" or "font-size" in elem.attrib: elem.attrib["font-size"] = str(t_fs)
            if "fill" in elem.attrib and isc.norm_color(elem.attrib["fill"]): elem.attrib["fill"] = tokens["text_color"]
        elif tag == "marker":
            elem.attrib.setdefault("markerWidth", "6"); elem.attrib.setdefault("markerHeight", "6")
        elif tag in isc.SHAPE_TAGS:
            if "fill" in elem.attrib and (c := isc.norm_color(elem.attrib["fill"])): elem.attrib["fill"] = cmap.get(c, tokens["primary_color"])
            if "stroke" in elem.attrib and isc.norm_color(elem.attrib["stroke"]): elem.attrib["stroke"] = tokens["stroke_color"]
            if is_grid: elem.attrib["stroke-dasharray"], elem.attrib["stroke-opacity"] = tokens["gridline_dash"], "0.3"
            elif "stroke-width" in elem.attrib: elem.attrib["stroke-width"] = str(tokens["stroke_width"])
            if tag == "rect" and not _is_bg_rect(elem, fig_w, fig_h): elem.attrib["rx"] = str(tokens["corner_radius"])
        if "style" in elem.attrib: elem.attrib["style"] = rewrite_inline_style(elem.attrib["style"], cmap, tokens, is_text, t_fs)
        if tag == "style" and elem.text: elem.text = rewrite_css_style_block(elem.text, cmap, tokens)
    terms_applied = apply_terms_to_element(root, terms) if terms else 0
    embedded_ids = embed_asset_icons(root, asset_items, cmap, tokens, info, uncertainties)
    out_svg.parent.mkdir(parents=True, exist_ok=True); out_svg.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
    return {"terms_replaced": terms_applied, "embedded_asset_ids": embedded_ids}

def render_png(svg_path: Path, png_path: Path) -> str | None:
    for tool, cmd in (("rsvg-convert", ["rsvg-convert", "-f", "png", "-o", str(png_path), str(svg_path)]), ("inkscape", ["inkscape", str(svg_path), "--export-filename", str(png_path)])):
        if shutil.which(tool) and subprocess.run(cmd, capture_output=True).returncode == 0 and png_path.exists() and png_path.stat().st_size > 0: return tool
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(url=str(svg_path), write_to=str(png_path))
        if png_path.exists() and png_path.stat().st_size > 0: return "cairosvg"
    except Exception: pass
    return None

def main() -> int:
    ap = argparse.ArgumentParser(description="Unify SVG series styles, assets, and terminology for G01.")
    ap.add_argument("--input-dir", default=""); ap.add_argument("--case-json", default="")
    ap.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    ap.add_argument("--work-dir", type=Path, default=None); ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    case_root, cj_path, case_meta = isc.resolve_case_inputs(args.input_dir or None, args.case_json or None)
    case_id, out_dir = str(case_meta.get("case_id") or case_root.name), args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    disc = isc.find_case_files(case_root, case_meta)
    warnings: list[dict[str, str]] = [{"file": cj_path.name, "issue": "corrupt_json", "detail": "Corrupt case manifest JSON."}] if (cj_path and not case_meta) else []
    series_svgs, terms = disc["series_svgs"], isc.parse_terms_csv(disc["terms_csv_path"])
    tokens = extract_style_tokens(disc["style_path"], disc["mplstyle_files"], disc["css_files"], warnings)
    cmap, semantic_map = collect_color_map(series_svgs, tokens)
    before_infos = []
    for p in series_svgs:
        try: before_infos.append(isc.analyze_svg(p))
        except Exception: pass
    cons_before = isc.compute_series_consistency(before_infos, {c.lower() for c in tokens["palette"]} | LIGHT_NEUTRALS | DARK_NEUTRALS)
    asset_map_out: str | None = None
    if disc["assets_map_path"] and disc["assets_map_path"].is_file() and isc.safe_load_json(disc["assets_map_path"], warnings, expect_dict=True) is not None:
        shutil.copy2(disc["assets_map_path"], out_dir / "asset_mapping.json"); asset_map_out = "asset_mapping.json"

    unified_figures, after_infos, renderers_used, uncertainties, seen_missing = [], [], [], [{"issue_type": "parse_warning", **w} for w in warnings], set()
    for svg_p in series_svgs:
        try:
            before_info = isc.analyze_svg(svg_p)
            asset_items, missing_assets = parse_assets_instructions(disc["assets_map_path"], disc["asset_svgs"], svg_p.name, [])
            for ma in missing_assets:
                if ma not in seen_missing:
                    seen_missing.add(ma); uncertainties.append({"issue_type": "missing_asset_file", "file": ma, "detail": f"Referenced in assets_map.json for {svg_p.name} but missing on disk."})
            out_svg = out_dir / svg_p.name
            meta = unify_svg(svg_p, out_svg, cmap, tokens, terms, asset_items, uncertainties)
            out_png = out_dir / f"{svg_p.stem}.png"
            if used_r := render_png(out_svg, out_png):
                if used_r not in renderers_used: renderers_used.append(used_r)
            after_info = isc.analyze_svg(out_svg); after_infos.append(after_info)
            unified_figures.append({"source_file": svg_p.name, "svg_path": out_svg.name, "png_path": out_png.name if used_r else None, "orientation": after_info["orientation"], "aspect_ratio": after_info["aspect_ratio"], "node_count_before": before_info["shape_count"], "node_count_after": after_info["shape_count"], "connector_count_before": before_info["connector_count"], "connector_count_after": after_info["connector_count"], "embedded_asset_ids": meta["embedded_asset_ids"], "terms_replaced": meta["terms_replaced"]})
        except Exception as exc:
            uncertainties.append({"issue_type": "corrupt_svg_input", "file": svg_p.name, "detail": str(exc)})

    allowed_pal = {c.lower() for c in tokens["palette"]} | LIGHT_NEUTRALS | DARK_NEUTRALS | {tokens["stroke_color"].lower(), tokens["text_color"].lower(), tokens["background_color"].lower()}
    cons_after = isc.compute_series_consistency(after_infos, allowed_pal)
    consistency_metrics = {"before": cons_before["overall_score"], "after": cons_after["overall_score"], "delta": round(cons_after["overall_score"] - cons_before["overall_score"], 1), "after_detail": cons_after}
    tokens["semantic_color_mapping"], tokens["consistency_metrics"] = semantic_map, consistency_metrics
    tokens["style_patch"] = {"font_family": tokens["font_family"], "font_scale": tokens["font_scale"], "stroke_width": tokens["stroke_width"], "corner_radius": tokens["corner_radius"], "palette": tokens["palette"]}
    style_cfg_path = out_dir / "unified_style_config.json"
    style_cfg_path.write_text(json.dumps(tokens, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.work_dir:
        args.work_dir.mkdir(parents=True, exist_ok=True)
        (args.work_dir / "style_sheet.json").write_text(json.dumps(tokens, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    contract = case_meta.get("output_contract") or {}
    if isinstance(contract, dict):
        for spec in contract.values():
            tval = spec.get("value") if isinstance(spec, dict) else spec
            if not isinstance(tval, str) or tval.strip() == "result.json": continue
            trel = tval.strip(); tpath = out_dir / trel
            if not tpath.exists():
                low = trel.lower(); tpath.parent.mkdir(parents=True, exist_ok=True)
                if "style" in low and trel.endswith(".json"): shutil.copy2(style_cfg_path, tpath)
                elif "asset" in low and asset_map_out: shutil.copy2(out_dir / asset_map_out, tpath)
                elif trel.endswith(".svg") and unified_figures: shutil.copy2(out_dir / next((f["svg_path"] for f in unified_figures if Path(f["svg_path"]).stem.lower() in low), unified_figures[0]["svg_path"]), tpath)
                elif trel.endswith(".png") and unified_figures and (mp := next((f["png_path"] for f in unified_figures if f.get("png_path") and Path(f["png_path"]).stem.lower() in low), None)): shutil.copy2(out_dir / mp, tpath)

    if not unified_figures and disc["raster_files"]:
        status, reason = "partial", "Raster-only inputs detected; extracted unified_style_config.json without generative image editing."
        uncertainties.append({"issue_type": "raster_only_requires_image_editor", "detail": reason})
    elif not unified_figures and not series_svgs:
        status, reason = "cannot_determine", "No usable series SVG or raster figures found in input directory."
        uncertainties.append({"issue_type": "missing_series_inputs", "detail": reason})
    elif not unified_figures:
        status, reason = "failed", "All discovered series SVG inputs were corrupt or unparseable."
    elif uncertainties:
        status, reason = "partial", f"Unified {len(unified_figures)} series SVG(s) with {len(uncertainties)} input/asset warning(s)."
    else:
        status, reason = "success", f"Unified {len(unified_figures)} series figure(s) (consistency {cons_before['overall_score']}->{cons_after['overall_score']}), style tokens, assets, and terminology."

    payload = {"case_id": case_id, "status": status, "status_reason": reason, "result": {"unified_figures": unified_figures, "style_config": style_cfg_path.name, "asset_mapping": asset_map_out, "semantic_color_mapping": semantic_map, "consistency_metrics": consistency_metrics, "renderers_used": renderers_used, "raster_inputs": [p.name for p in disc["raster_files"]]}, "evidence": isc.build_evidence(case_root, case_meta, disc), "uncertainties": uncertainties}
    (out_dir / "result.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for p in ([args.out] if args.out else []) + ([args.work_dir / "unify_summary.json"] if args.work_dir else []):
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Unified {len(unified_figures)} series SVG(s) into {out_dir}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
