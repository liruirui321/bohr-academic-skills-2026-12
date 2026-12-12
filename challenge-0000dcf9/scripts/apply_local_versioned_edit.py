#!/usr/bin/env python3
"""Surgical local edit & version protection applier for G03 (PNG, SVG DOM, JSON)."""
from __future__ import annotations

import argparse
import colorsys
import json
import re
import shutil
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_versioned_edit_case as ivec  # noqa: E402


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def resolve_font(size: int):
    from PIL import ImageFont  # type: ignore

    for cand in ivec.FONT_CANDIDATES:
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                continue
    return ImageFont.load_default()

def hex_to_rgb(h: str) -> tuple[int, int, int]:
    t = h.strip().lstrip("#")
    s = "".join(ch * 2 for ch in t) if len(t) == 3 else t
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def _svg_col(val: str | None) -> tuple[int, int, int] | None:
    if not val or val.strip().lower() in ("none", "transparent"):
        return None
    if (s := val.strip()).startswith("#"):
        return hex_to_rgb(s) if len(s) in (4, 7) else (30, 41, 59)
    return {"white": (255, 255, 255), "black": (0, 0, 0), "red": (220, 38, 38), "blue": (37, 99, 235), "green": (16, 185, 129), "gray": (100, 116, 139)}.get(s.lower(), (51, 65, 85))

def render_svg_to_png(svg_path: Path, png_path: Path) -> None:
    png_path.parent.mkdir(parents=True, exist_ok=True)
    for cmd in (["rsvg-convert", "-f", "png", "-o", str(png_path), str(svg_path)], ["inkscape", str(svg_path), "--export-type=png", f"--export-filename={png_path}"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, check=True)
            return
    from PIL import Image, ImageDraw  # type: ignore

    root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    vb = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", root.attrib.get("viewBox", ""))]
    w, h = (int(vb[2]), int(vb[3])) if len(vb) == 4 else (int(ivec._num(root.attrib.get("width"), 800)), int(ivec._num(root.attrib.get("height"), 500)))
    im = Image.new("RGB", (max(1, w), max(1, h)), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    def _draw(el: ET.Element, tx: float = 0.0, ty: float = 0.0) -> None:
        if m := re.search(r"translate\(\s*(-?\d+(?:\.\d+)?)(?:[\s,]+(-?\d+(?:\.\d+)?))?\s*\)", el.attrib.get("transform", "")):
            tx, ty = tx + float(m.group(1)), ty + float(m.group(2) or 0.0)
        tag, a = el.tag.split("}", 1)[-1].lower(), el.attrib
        fill, stroke, sw = _svg_col(a.get("fill")), _svg_col(a.get("stroke")), max(1, int(round(ivec._num(a.get("stroke-width"), 1.0))))
        if tag == "rect":
            draw.rectangle([ivec._num(a.get("x")) + tx, ivec._num(a.get("y")) + ty, ivec._num(a.get("x")) + tx + ivec._num(a.get("width")), ivec._num(a.get("y")) + ty + ivec._num(a.get("height"))], fill=fill, outline=stroke, width=sw if stroke else 0)
        elif tag in ("circle", "ellipse"):
            cx, cy, rx, ry = ivec._num(a.get("cx")) + tx, ivec._num(a.get("cy")) + ty, ivec._num(a.get("r" if tag == "circle" else "rx")), ivec._num(a.get("r" if tag == "circle" else "ry"))
            draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=fill, outline=stroke, width=sw if stroke else 0)
        elif tag == "line":
            draw.line([(ivec._num(a.get("x1")) + tx, ivec._num(a.get("y1")) + ty), (ivec._num(a.get("x2")) + tx, ivec._num(a.get("y2")) + ty)], fill=stroke or (15, 23, 42), width=sw)
        elif tag in ("polygon", "polyline") and len(pts := [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", a.get("points", ""))]) >= 4:
            xy = [(pts[i] + tx, pts[i + 1] + ty) for i in range(0, len(pts) - 1, 2)]
            draw.polygon(xy, fill=fill, outline=stroke) if tag == "polygon" else draw.line(xy, fill=stroke or (15, 23, 42), width=sw)
        elif tag == "text" and (txt := "".join(el.itertext()).strip()):
            fs = max(10, int(round(ivec._num(a.get("font-size"), 14.0))))
            draw.text((ivec._num(a.get("x")) + tx, max(0.0, ivec._num(a.get("y")) + ty - fs)), txt, fill=fill or (15, 23, 42), font=resolve_font(fs))
        for child in el:
            _draw(child, tx, ty)
    _draw(root)
    im.save(png_path, format="PNG")

def sample_border_bg(im, bbox: list[int]) -> tuple[int, int, int]:
    w, h, (x1, y1, x2, y2) = *im.size, (max(0, bbox[0]), max(0, bbox[1]), min(im.size[0] - 1, bbox[2]), min(im.size[1] - 1, bbox[3]))
    pts = [(xx, yy) for xx in range(x1, x2 + 1, max(1, (x2 - x1) // 16)) for yy in (max(0, y1 - 2), min(h - 1, y2 + 2))] + [(xx, yy) for yy in range(y1, y2 + 1, max(1, (y2 - y1) // 12)) for xx in (max(0, x1 - 2), min(w - 1, x2 + 2))]
    samples = [px[:3] if isinstance(px := im.getpixel(p), tuple) else (px, px, px) for p in pts]
    return tuple(int(statistics.median(s[c] for s in samples)) for c in range(3)) if samples else (255, 255, 255)  # type: ignore[return-value]

def make_feather_mask(bw: int, bh: int, feather_px: int):
    from PIL import Image, ImageDraw, ImageFilter  # type: ignore

    if feather_px <= 0:
        return Image.new("L", (bw, bh), 255)
    mask, inset = Image.new("L", (bw, bh), 0), min(feather_px, max(1, min(bw, bh) // 8))
    ImageDraw.Draw(mask).rectangle([inset, inset, max(inset, bw - 1 - inset), max(inset, bh - 1 - inset)], fill=255)
    return mask.filter(ImageFilter.GaussianBlur(radius=max(1, feather_px // 2)))

def apply_composite_crop(canvas, edit: dict[str, Any], case_root: Path) -> None:
    from PIL import Image, ImageChops  # type: ignore

    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    bw, bh, src_name = x2 - x1, y2 - y1, str(edit.get("source_image") or "reference.png")
    if not (src_path := ivec.resolve_case_file(src_name, case_root)):
        raise FileNotFoundError(f"Source '{src_name}' not found for {edit.get('id')}")
    with Image.open(src_path) as sim_raw:
        sim = sim_raw.convert("RGBA")
        patch = sim.crop(ivec.clamp_bbox(sb, *sim.size)) if isinstance(sb := edit.get("source_bbox"), list) and len(sb) == 4 else sim
        if edit.get("key_bg") is True:
            kt, px = int(edit.get("key_threshold", 242)), patch.load()
            for yy in range(patch.size[1]):
                for xx in range(patch.size[0]):
                    if min(px[xx, yy][:3]) >= kt:
                        px[xx, yy] = (*px[xx, yy][:3], 0)
        resized = patch.resize((bw, bh), Image.Resampling.LANCZOS)
        alpha = ImageChops.multiply(resized.getchannel("A"), make_feather_mask(bw, bh, int(edit.get("feather_px", 0)))) if int(edit.get("feather_px", 0)) > 0 else resized.getchannel("A")
        canvas.paste(resized.convert("RGB"), (x1, y1), alpha)

def apply_recolor(canvas, edit: dict[str, Any]) -> None:
    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    t_h, t_s, t_v = colorsys.rgb_to_hsv(*(c / 255.0 for c in hex_to_rgb(str(edit.get("target_color") or "#2563EB"))))
    bg, src, tol, px = sample_border_bg(canvas, [x1, y1, x2, y2]), hex_to_rgb(str(edit["source_color"])) if edit.get("source_color") else None, float(edit.get("color_tolerance", 65.0)), canvas.load()
    for yy in range(y1, y2):
        for xx in range(x1, x2):
            r, g, b = px[xx, yy][:3]
            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) >= 28 and (not src or ((r - src[0]) ** 2 + (g - src[1]) ** 2 + (b - src[2]) ** 2) ** 0.5 <= tol):
                _, s_cur, v_cur = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                px[xx, yy] = tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb(t_h, max(t_s * 0.85, min(1.0, (t_s + s_cur) * 0.5)) if t_s > 0.08 else t_s, v_cur if t_s > 0.08 else (0.5 * v_cur + 0.5 * t_v)))

def apply_material_finish(canvas, edit: dict[str, Any]) -> None:
    from PIL import ImageEnhance, ImageFilter  # type: ignore

    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    bg, style = sample_border_bg(canvas, [x1, y1, x2, y2]), str(edit.get("material_style") or "metallic").lower()
    crop = canvas.crop((x1, y1, x2, y2)).convert("RGB")
    bw, bh, cpx = *crop.size, crop.load()
    mod = ImageEnhance.Sharpness(ImageEnhance.Contrast(crop).enhance(1.35)).enhance(1.4) if style in ("glossy", "metallic", "specular") else (ImageEnhance.Color(ImageEnhance.Contrast(crop).enhance(0.82)).enhance(0.75).filter(ImageFilter.GaussianBlur(radius=1.0)) if style in ("matte", "frosted", "soft") else crop.copy())
    mpx = mod.load()
    for yy in range(bh):
        for xx in range(bw):
            r, g, b = cpx[xx, yy]
            if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) < 28:
                mpx[xx, yy] = (r, g, b)
            elif style in ("glossy", "metallic", "specular"):
                mpx[xx, yy] = tuple(min(255, c + int(42 * max(0.0, 1.0 - abs((xx / max(1, bw)) + (yy / max(1, bh)) - 0.7) * 2.4))) for c in mpx[xx, yy])
            elif style not in ("matte", "frosted", "soft") and (xx + yy) % 8 < 2:
                mpx[xx, yy] = (max(0, r - 35), max(0, g - 35), max(0, b - 35))
    canvas.paste(mod, (x1, y1))

def apply_shape_replace(canvas, edit: dict[str, Any]) -> None:
    from PIL import Image, ImageDraw  # type: ignore
    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    bw, bh, s = x2 - x1, y2 - y1, 2
    bg, fill, stroke = hex_to_rgb(str(edit["bg_color"])) if edit.get("bg_color") else sample_border_bg(canvas, [x1, y1, x2, y2]), hex_to_rgb(str(edit.get("target_color") or "#2563EB")), hex_to_rgb(str(edit.get("stroke_color") or "#1E293B"))
    shape, lbl, pad = str(edit.get("shape") or "rounded_rect").lower(), str(edit.get("label") or "").strip(), max(6, min(bw, bh) // 10) * s
    patch, box = Image.new("RGB", (bw * s, bh * s), bg), [pad, pad, bw * s - pad, bh * s - pad]
    draw = ImageDraw.Draw(patch)
    if shape in ("circle", "ellipse"):
        draw.ellipse(box, fill=fill, outline=stroke, width=2 * s)
    elif shape == "diamond":
        draw.polygon([(bw * s / 2.0, pad), (bw * s - pad, bh * s / 2.0), (bw * s / 2.0, bh * s - pad), (pad, bh * s / 2.0)], fill=fill, outline=stroke)
    elif shape == "triangle":
        draw.polygon([(bw * s / 2.0, pad), (bw * s - pad, bh * s - pad), (pad, bh * s - pad)], fill=fill, outline=stroke)
    else:
        draw.rounded_rectangle(box, radius=8 * s, fill=fill, outline=stroke, width=2 * s)
    if lbl:
        fnt, tb = resolve_font(max(11, min(16, bh // 3)) * s), draw.textbbox((0, 0), lbl, font=resolve_font(max(11, min(16, bh // 3)) * s))
        draw.text(((bw * s - (tb[2] - tb[0])) / 2.0, (bh * s - (tb[3] - tb[1])) / 2.0 - s), lbl, font=fnt, fill=(255, 255, 255) if (0.299 * fill[0] + 0.587 * fill[1] + 0.114 * fill[2]) < 145 else (15, 23, 42))
    canvas.paste(patch.resize((bw, bh), Image.Resampling.LANCZOS), (x1, y1))

def apply_patch_from_image(canvas, edit: dict[str, Any], search_roots: list[Path], use_feather: bool) -> None:
    from PIL import Image  # type: ignore
    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    src_name = str(edit.get("candidate_image") or edit.get("source_image") or "")
    if not (src_path := Path(src_name) if Path(src_name).is_file() else next((p for r in search_roots if (p := ivec.resolve_case_file(src_name, r))), None)) or not src_path.is_file():
        raise FileNotFoundError(f"Source/candidate image '{src_name}' not found")
    with Image.open(src_path) as sim:
        s_rgb = sim.convert("RGB").resize(canvas.size, Image.Resampling.LANCZOS) if sim.size != canvas.size else sim.convert("RGB")
        canvas.paste(s_rgb.crop((x1, y1, x2, y2)), (x1, y1), make_feather_mask(x2 - x1, y2 - y1, int(edit.get("feather_px", 2))) if use_feather else None)

def _dom_diff(mode: str, pre: dict[str, Any], post: dict[str, Any], tids: set[str], locked_ids: set[str], violations: list[str]) -> dict[str, Any]:
    unchanged = [k for k, v in pre["elements"].items() if post["elements"].get(k, {}).get("sha256") == v["sha256"]]
    modified = [k for k in pre["elements"] if k not in unchanged]
    return {"mode": mode, "target_ids": sorted(tids), "modified_ids": sorted(modified), "unchanged_ids": sorted(unchanged), "non_target_drift_ids": sorted(k for k in modified if k not in tids), "locked_ids_intact": all(l in unchanged or l not in pre["elements"] for l in locked_ids), "global_invariants_preserved": pre["global_hashes"] == post["global_hashes"], "freeze_zone_violations": violations, "before_hashes": {k: v["sha256"] for k, v in pre["elements"].items()}, "after_hashes": {k: v["sha256"] for k, v in post["elements"].items()}}

def apply_svg_dom_edits(base_svg: Path, edits: list[dict[str, Any]], locked_ids: set[str], case_root: Path, revised_svg: Path) -> tuple[dict[str, Any], list[tuple[int, int, int, int]]]:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    if (pre := ivec.inspect_svg_dom(base_svg)).get("corrupt"):
        raise ValueError(f"Corrupt SVG XML in {base_svg.name}: {pre.get('error')}")
    root = ET.fromstring(base_svg.read_text(encoding="utf-8", errors="replace"))
    by_id, tids, violations, boxes, w, h = {el.attrib["id"]: el for el in root.iter() if el.attrib.get("id")}, set(), [], [], int(pre["width"]), int(pre["height"])
    for e in edits:
        act = str(e.get("action") or "").lower()
        cand = [str(x) for x in (e.get("target_ids") or ([e["target_id"]] if e.get("target_id") else []))] or [eid for eid, info in pre["elements"].items() if isinstance(eb := e.get("bbox"), list) and len(eb) == 4 and (b := info.get("bbox")) and b[0] >= eb[0] and b[1] >= eb[1] and b[2] <= eb[2] and b[3] <= eb[3]]
        for tid in cand:
            if tid in locked_ids and act != "restore_region":
                violations.append(f"Blocked mutation of locked_id '{tid}' by edit '{e.get('id')}'")
            elif (el := by_id.get(tid)) is not None:
                tids.add(tid)
                if isinstance(b := pre["elements"].get(tid, {}).get("bbox"), list) and len(b) == 4:
                    boxes.append(ivec.clamp_bbox([b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2], w, h))
                if act in ("recolor", "set_style", "shape_replace") and e.get("target_color"):
                    el.set("fill", str(e["target_color"]))
                    if e.get("stroke_color"):
                        el.set("stroke", str(e["stroke_color"]))
                elif act == "material_finish":
                    st = str(e.get("material_style") or "metallic").lower()
                    el.set("fill-opacity", "0.85" if st in ("matte", "frosted") else "1.0")
                    el.set("stroke-width", str(e.get("stroke_width") or ("3" if st in ("metallic", "glossy") else "1.5")))
                elif act in ("text_update", "attribute_edit"):
                    if e.get("target_text") is not None:
                        el.text = str(e["target_text"])
                    for ak, av in (e.get("attributes") or {}).items():
                        if ak != "id":
                            el.set(str(ak), str(av))
                elif act in ("restore_region", "composite_crop") and e.get("source_image") and (sp := ivec.resolve_case_file(str(e["source_image"]), case_root)) and sp.suffix.lower() == ".svg":
                    if (sel := next((c for c in ET.fromstring(sp.read_text(encoding="utf-8", errors="replace")).iter() if c.attrib.get("id") == str(e.get("source_id") or tid)), None)) is not None:
                        el.tag, el.attrib, el.text, el.tail, el[:] = sel.tag, dict(sel.attrib), sel.text, sel.tail, list(sel)
                        el.set("id", tid)
        if isinstance(e.get("bbox"), list) and len(e["bbox"]) == 4:
            boxes.append(ivec.clamp_bbox(e["bbox"], w, h))
    revised_svg.parent.mkdir(parents=True, exist_ok=True)
    revised_svg.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
    return _dom_diff("svg_dom", pre, ivec.inspect_svg_dom(revised_svg), tids, locked_ids, violations), boxes

def apply_scene_json_edits(scene_path: Path, edits: list[dict[str, Any]], locked_ids: set[str], out_json: Path) -> dict[str, Any]:
    pre, raw = ivec.inspect_scene_json(scene_path), json.loads(scene_path.read_text(encoding="utf-8-sig"))
    items = raw.get("elements") or raw.get("nodes") or []
    by_id, tids, violations = {str(it.get("id")): it for it in (items.values() if isinstance(items, dict) else items) if isinstance(it, dict) and it.get("id")}, set(), []
    for e in edits:
        act = str(e.get("action") or "").lower()
        for tid in (e.get("target_ids") or ([e["target_id"]] if e.get("target_id") else [])):
            if str(tid) in locked_ids and act != "restore_region":
                violations.append(f"Blocked locked_id '{tid}'")
            elif (item := by_id.get(str(tid))) is not None:
                tids.add(str(tid))
                if e.get("target_color"):
                    item["fill"] = str(e["target_color"])
                if e.get("target_text") is not None:
                    item["text"] = str(e["target_text"])
                item.update({k: v for k, v in (e.get("attributes") or {}).items() if k != "id"})
    _write_json(out_json, raw)
    return _dom_diff("scene_json", pre, ivec.inspect_scene_json(out_json), tids, locked_ids, violations)

def build_edit_mask(size: tuple[int, int], edit_boxes: list[tuple[int, int, int, int]]):
    from PIL import Image  # type: ignore
    mask = Image.new("L", size, 0)
    for box in edit_boxes:
        mask.paste(255, box)
    return mask

def compute_pixel_stats(base_im, out_im, edit_boxes: list[tuple[int, int, int, int]]) -> dict[str, Any]:
    from PIL import ImageChops  # type: ignore
    w, h = base_im.size
    mask, inv_mask = build_edit_mask((w, h), edit_boxes), ImageChops.invert(build_edit_mask((w, h), edit_boxes))
    dr, dg, db = ImageChops.difference(base_im.convert("RGB"), out_im.convert("RGB")).split()
    any_diff = ImageChops.lighter(dr, ImageChops.lighter(dg, db)).point(lambda v: 255 if v > 0 else 0)
    out_tot, tgt_tot = inv_mask.histogram()[255], mask.histogram()[255]
    out_chg, tgt_chg = ImageChops.darker(any_diff, inv_mask).histogram()[255], ImageChops.darker(any_diff, mask).histogram()[255]
    return {"total_pixels": w * h, "outside_total_pixels": out_tot, "outside_changed_pixels": out_chg, "pixel_invariance_outside_edit_pct": 100.0 if out_tot == 0 else round(100.0 * (out_tot - out_chg) / out_tot, 4), "target_total_pixels": tgt_tot, "target_changed_pixels": tgt_chg, "target_change_pct": 0.0 if tgt_tot == 0 else round(100.0 * tgt_chg / tgt_tot, 4)}

def verify_prior_edits(priors: list[dict[str, Any]], base_rgb, out_rgb, edits: list[dict[str, Any]], case_root: Path, dom_diff: dict[str, Any] | None) -> tuple[list[dict[str, Any]], list[str]]:
    from PIL import Image  # type: ignore

    w, h = out_rgb.size
    nr_boxes = [ivec.clamp_bbox(e["bbox"], w, h) for e in edits if isinstance(e.get("bbox"), list) and len(e["bbox"]) == 4 and str(e.get("action") or "").lower() != "restore_region"]
    nr_tids = {str(t) for e in edits if str(e.get("action") or "").lower() != "restore_region" for t in (e.get("target_ids") or ([e["target_id"]] if e.get("target_id") else []))}
    preserved_list, regressions = [], []
    for p in priors:
        pid, pb, ptid, psrc = str(p.get("id") or "PRIOR"), p.get("bbox"), p.get("target_id"), p.get("source_image")
        overlapped = (isinstance(pb, list) and len(pb) == 4 and any(pb[0] < eb[2] and pb[2] > eb[0] and pb[1] < eb[3] and pb[3] > eb[1] for eb in nr_boxes)) or (ptid and str(ptid) in nr_tids)
        matched_src = True
        if psrc and (sp := ivec.resolve_case_file(str(psrc), case_root)):
            if sp.suffix.lower() == ".svg" and dom_diff and ptid:
                if (pre_h := ivec.inspect_svg_dom(sp)["elements"].get(str(ptid), {}).get("sha256")) and (post_h := dom_diff["after_hashes"].get(str(ptid))) and pre_h != post_h:
                    matched_src = False
                    regressions.append(f"{pid}: SVG '{ptid}' drifted from {sp.name}")
            elif sp.suffix.lower() in (".png", ".jpg", ".jpeg") and isinstance(pb, list) and len(pb) == 4:
                with Image.open(sp) as sim:
                    if sim.size == out_rgb.size:
                        cb = ivec.clamp_bbox(pb, w, h)
                        if sim.convert("RGB").crop(cb).tobytes() != base_rgb.crop(cb).tobytes():
                            regressions.append(f"{pid}: base_image regressed vs {sp.name} in {cb}")
                        if sim.convert("RGB").crop(cb).tobytes() != out_rgb.crop(cb).tobytes():
                            matched_src = False
        preserved_list.append({**p, "preserved": (not overlapped) and matched_src})
    return preserved_list, regressions

def build_before_after_strip(base_im, out_im, case_id: str, base_ver: str, base_name: str, edit_boxes: list[tuple[int, int, int, int]], prot_boxes: list[tuple[int, int, int, int]], stats: dict[str, Any], dest: Path) -> None:
    from PIL import Image, ImageDraw  # type: ignore
    bw, bh = base_im.size
    scale = min(1.0, 640 / max(1, bw))
    pw, ph, pad, gap, hdr_h, lbl_h = max(120, int(round(bw * scale))), max(90, int(round(bh * scale))), 24, 28, 68, 30
    canvas = Image.new("RGB", (pad * 2 + pw * 2 + gap, hdr_h + lbl_h + ph + pad), (248, 250, 252))
    draw, f_hdr, f_sub = ImageDraw.Draw(canvas), resolve_font(17), resolve_font(13)
    draw.text((pad, 14), f"{case_id} | Base: {base_ver} ({base_name}) -> Output: figure.png", font=f_hdr, fill=(15, 23, 42))
    draw.text((pad, 40), f"Outside-Edit Invariance: {stats['pixel_invariance_outside_edit_pct']:.2f}% (changed={stats['outside_changed_pixels']}) | Target Changed: {stats['target_change_pct']:.1f}%", font=f_sub, fill=(22, 101, 52) if stats["outside_changed_pixels"] == 0 else (180, 83, 9))
    lx, ly, rx, ry = pad, hdr_h + lbl_h, pad + pw + gap, hdr_h + lbl_h
    draw.text((lx, hdr_h + 4), f"BEFORE (Pinned Base: {base_name})", font=f_sub, fill=(51, 65, 85))
    draw.text((rx, hdr_h + 4), "AFTER (Surgical Edit Output: figure.png)", font=f_sub, fill=(30, 64, 175))
    for ox, oy, src, col in ((lx, ly, base_im, (148, 163, 184)), (rx, ry, out_im, (59, 130, 246))):
        canvas.paste(src.convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS), (ox, oy))
        draw.rectangle([ox, oy, ox + pw, oy + ph], outline=col, width=2)
    for x1, y1, x2, y2 in edit_boxes:
        sx1, sy1, sx2, sy2 = int(x1 * scale), int(y1 * scale), int(x2 * scale), int(y2 * scale)
        draw.rectangle([lx + sx1, ly + sy1, lx + sx2, ly + sy2], outline=(217, 119, 6), width=2)
        draw.rectangle([rx + sx1, ry + sy1, rx + sx2, ry + sy2], outline=(220, 38, 38), width=2)
    for x1, y1, x2, y2 in prot_boxes:
        sx1, sy1, sx2, sy2 = int(x1 * scale), int(y1 * scale), int(x2 * scale), int(y2 * scale)
        for ox, oy in ((lx, ly), (rx, ry)):
            draw.rectangle([ox + sx1, oy + sy1, ox + sx2, oy + sy2], outline=(5, 150, 105), width=2)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, format="PNG")

def main() -> int:
    from PIL import Image, ImageChops  # type: ignore

    parser = argparse.ArgumentParser(description="Apply surgical versioned local edits for G03")
    for flg in ("--case-json", "--input-dir", "--plan-json", "--out-dir"):
        parser.add_argument(flg, type=Path)
    args = parser.parse_args()
    if (info := ivec.inspect_case(args.case_json, args.input_dir)).get("corrupt_inputs"):
        return print(json.dumps({"status": "failed", "errors": info["corrupt_inputs"]}), file=sys.stderr) or 1
    case_root, lineage = Path(info["input_dir"]), info["version_lineage"]
    case_meta = ivec.load_case_meta(Path(info["case_json"]) if info.get("case_json") else None, case_root)
    out_dir = (args.out_dir or (Path("/app/output") if Path("/app").exists() else Path("output"))).resolve()
    work_dir = out_dir.parent / "work"
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    plan_path = args.plan_json or next((p for p in (Path("/app/work/edit_plan.json"), work_dir / "edit_plan.json", Path("work/edit_plan.json")) if p.is_file()), None)
    try:
        if not plan_path or not plan_path.is_file():
            raise FileNotFoundError("Missing edit_plan.json")
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        if not isinstance(plan, dict):
            raise ValueError("edit_plan.json must be a JSON object")
    except Exception as exc:
        return print(json.dumps({"case_id": case_meta.get("case_id"), "status": "failed", "errors": [f"Invalid edit_plan.json: {exc}"]}), file=sys.stderr) or 1
    base_img, base_ver = str(plan.get("base_image") or lineage["base_image"]), str(plan.get("base_version") or lineage["base_version"])
    plan["base_image"], plan["base_version"] = base_img, base_ver
    if not (base_path := ivec.resolve_case_file(base_img, case_root)):
        return print(json.dumps({"case_id": case_meta.get("case_id"), "status": "failed", "errors": [f"Pinned base image '{base_img}' not found under {case_root}"]}), file=sys.stderr) or 1
    shutil.copy2(base_path, rollback_p := work_dir / f"rollback_snapshot{base_path.suffix.lower()}")
    edits, locked_ids, contract = plan.get("edits") or [], set(str(x) for x in (plan.get("locked_ids") or []) + (lineage.get("locked_ids") or [])), case_meta.get("output_contract") or {}
    fig_name, cmp_name, chg_name = str((contract.get("figure") or {}).get("value") or "figure.png"), str((contract.get("comparison") or {}).get("value") or "before_after.png"), str((contract.get("changes") or {}).get("value") or "changes.md")
    dom_diff, edit_boxes, methods = None, [], sorted({str(e.get("action") or "").lower() for e in edits if e.get("action")})
    svg_rel = str(contract["figure_svg"]["value"]) if isinstance(contract, dict) and isinstance(contract.get("figure_svg"), dict) and contract["figure_svg"].get("value") else None
    if base_path.suffix.lower() == ".svg":
        svg_dest = out_dir / svg_rel if svg_rel else work_dir / "revised.svg"
        render_svg_to_png(base_path, base_png := work_dir / "base_render.png")
        dom_diff, edit_boxes = apply_svg_dom_edits(base_path, edits, locked_ids, case_root, svg_dest)
        render_svg_to_png(svg_dest, out_png := out_dir / fig_name)
        with Image.open(base_png) as bim, Image.open(out_png) as fim:
            base_rgb, canvas, (w, h) = bim.convert("RGB"), fim.convert("RGB"), bim.size
    else:
        with Image.open(base_path) as bim:
            base_rgb, canvas, (w, h) = bim.convert("RGB"), bim.convert("RGB"), bim.size
        dispatch = {"recolor": apply_recolor, "material_finish": apply_material_finish, "shape_replace": apply_shape_replace}
        for e in edits:
            act = str(e.get("action") or "").lower()
            edit_boxes.append(ivec.clamp_bbox(e["bbox"], w, h))
            if act == "composite_crop":
                apply_composite_crop(canvas, e, case_root)
            elif act in dispatch:
                dispatch[act](canvas, e)
            elif act in ("restore_region", "apply_candidate_patch"):
                apply_patch_from_image(canvas, e, [case_root] if act == "restore_region" else [work_dir, case_root], use_feather=(act == "apply_candidate_patch"))
            else:
                raise ValueError(f"Unsupported G03 edit action: {act!r}")
    if (sc_p := ivec.find_case_assets(case_root).get("scene_json")) and any(e.get("target_id") or e.get("target_ids") for e in edits) and dom_diff is None:
        dom_diff = apply_scene_json_edits(sc_p, edits, locked_ids, work_dir / "revised_scene.json")
    prot_src = (plan.get("protected_regions") or []) + (lineage.get("protected_regions") or [])
    prot_boxes = [ivec.clamp_bbox(p["bbox"], w, h) for p in prot_src if isinstance(p, dict) and isinstance(p.get("bbox"), list) and len(p["bbox"]) == 4]
    restore_boxes = [ivec.clamp_bbox(e["bbox"], w, h) for e in edits if str(e.get("action") or "").lower() == "restore_region" and isinstance(e.get("bbox"), list)]
    if base_path.suffix.lower() != ".svg":
        hard_prot = ImageChops.darker(build_edit_mask((w, h), prot_boxes), ImageChops.invert(build_edit_mask((w, h), restore_boxes)))
        canvas = Image.composite(canvas, base_rgb, ImageChops.darker(build_edit_mask((w, h), edit_boxes), ImageChops.invert(hard_prot)))
        canvas.save(out_dir / fig_name, format="PNG")
    stats = compute_pixel_stats(base_rgb, canvas, edit_boxes)
    preserved_priors, regressions = verify_prior_edits(plan.get("prior_confirmed_edits") or lineage.get("prior_confirmed_edits") or [], base_rgb, canvas, edits, case_root, dom_diff)
    build_before_after_strip(base_rgb, canvas, str(case_meta.get("case_id") or "G03"), base_ver, base_img, edit_boxes, prot_boxes, stats, out_dir / cmp_name)
    chg_lines = [f"# 局部修改与连续版本保护记录 ({case_meta.get('case_id') or 'G03'})", "", f"- `base_version`: `{base_ver}` | `base_image`: `{base_img}` | `reference_role`: `{lineage.get('reference_role', 'unknown')}` | `excluded`: `{', '.join(lineage.get('excluded_versions') or []) or 'none'}`", "", "## 已继承的往轮确认修改"] + ([f"- `{p.get('id', 'PRIOR')}` (round `{p.get('round', '?')}`): {p.get('description', '')} [{'已保留' if p.get('preserved') else '未保留/漂移'}]" for p in preserved_priors] or ["- 无额外历史待合并项；已完整保留指定底图全部已有内容。"]) + ["", "## 本轮局部修改明细", "| ID | Action | Target | Description |", "| --- | --- | --- | --- |"] + [f"| `{e.get('id')}` | `{e.get('action')}` | `{e.get('target_ids') or e.get('target_id') or e.get('bbox')}` | {e.get('description') or '-'} |" for e in edits] + ["", "## 像素不变性核验", f"- Outside invariance: `{stats['pixel_invariance_outside_edit_pct']:.4f}%` (`{stats['outside_changed_pixels']}/{stats['outside_total_pixels']}`) | Target changed: `{stats['target_changed_pixels']}/{stats['target_total_pixels']}` (`{stats['target_change_pct']:.2f}%`)"]
    (out_dir / chg_name).write_text("\n".join(chg_lines) + "\n", encoding="utf-8")
    diff_report = {"case_id": case_meta.get("case_id"), "base_version": base_ver, "base_image": base_img, "rollback_snapshot": str(rollback_p), "rollback_sha256": ivec.sha256_file(rollback_p), "figure_sha256": ivec.sha256_file(out_dir / fig_name), "pixel_stats": stats, "dom_diff": dom_diff, "regressions_detected": regressions}
    _write_json(work_dir / "version_diff_report.json", diff_report)
    if isinstance(contract.get("version_diff_report"), dict) and contract["version_diff_report"].get("value"):
        _write_json(out_dir / str(contract["version_diff_report"]["value"]), diff_report)
    _write_json(work_dir / "edit_manifest.json", {"case_id": case_meta.get("case_id"), "base_version": base_ver, "base_image": base_img, "edit_bboxes": [list(b) for b in edit_boxes], "protected_regions": prot_src, "prior_confirmed_edits": preserved_priors, "edits": edits, "pixel_stats": stats, "dom_diff": dom_diff})
    prot_intact = (stats["outside_changed_pixels"] == 0) and (dom_diff is None or (dom_diff["locked_ids_intact"] and not dom_diff["non_target_drift_ids"] and dom_diff["global_invariants_preserved"]))
    result = {"case_id": case_meta.get("case_id"), "status": "completed", "status_reason": f"Applied {len(edits)} surgical edit(s) on pinned base {base_ver} ({base_img}) with {stats['pixel_invariance_outside_edit_pct']:.2f}% outside-edit invariance.", "figure": fig_name, "comparison": cmp_name, "changes": chg_name, "uncertainties": [], "version_lineage": {"base_version": base_ver, "base_image": base_img, "reference_role": lineage.get("reference_role", "unknown"), "prior_confirmed_edits_preserved": all(p.get("preserved", True) for p in preserved_priors) and not regressions, "prior_confirmed_edits": preserved_priors, "rollback_snapshot": rollback_p.name}, "verification": {"method": ("svg_dom_surgical:" if dom_diff else "surgical_masked_compositor:") + "+".join(methods), "edit_bboxes": [list(b) for b in edit_boxes], "pixel_invariance_outside_edit_pct": stats["pixel_invariance_outside_edit_pct"], "outside_changed_pixels": stats["outside_changed_pixels"], "target_changed_pixels": stats["target_changed_pixels"], "protected_regions_intact": prot_intact, "dom_diff": dom_diff}, "result": {"base_version": base_ver, "base_image": base_img, "edit_bboxes": [list(b) for b in edit_boxes], "edits": [{"id": e.get("id"), "action": e.get("action"), "bbox": e.get("bbox"), "target_ids": e.get("target_ids") or ([e["target_id"]] if e.get("target_id") else [])} for e in edits], "pixel_stats": stats, "regressions_detected": regressions}, "evidence": [{"element_id": "G03_BASE_PIN", "source_document_id": "versions.json" if (case_root / "versions.json").is_file() else base_img, "locator": "base_image", "verbatim_excerpt": f"base_version={base_ver}, base_image={base_img}, outside_changed={stats['outside_changed_pixels']}"}]}
    if svg_rel and base_path.suffix.lower() == ".svg":
        result["figure_svg"] = svg_rel
    if isinstance(contract, dict):
        for k, spec in contract.items():
            if k not in result and isinstance(v := (spec.get("value") if isinstance(spec, dict) else spec), str) and (out_dir / v).is_file():
                result[k] = v
    _write_json(out_dir / "result.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
