#!/usr/bin/env python3
"""Deterministic text replacement, bilingual wrapping/reflow, typography normalization, and raster/SVG rendering for G04."""
from __future__ import annotations

import argparse, json, re, shutil, statistics, subprocess, sys, xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_text_figure_case as itfc  # noqa: E402

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_NUM = r"\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?"
_UNITS = r"(?:°[CFK]?|℃|℉|‰|%|(?:[μµunmkMGTp]?(?:m[²³]?|L|l|g|s|Hz|Pa|mol(?:/L)?|eV|Da|V|A|W|J|N|K|M|Ω)|ppm|ppb|rpm|min|bar|bp|kb|Mb|a\.u\.|wt%|vol%|at%|mol%)(?![A-Za-z]))"
_VAL_UNIT, _OP_NUM = rf"(?:[±<>≤≥~≈]\s*)?{_NUM}(?:\s*[±×\-–]\s*{_NUM})?\s*{_UNITS}", rf"[±<>≤≥~≈]\s*{_NUM}"
TOKEN_RE = re.compile(rf"{_VAL_UNIT}|{_OP_NUM}|[A-Za-z0-9_./+\-±×÷≤≥<>°%μµ²³⁻¹]+|\s+|[\u4e00-\u9fff]|.")
CLOSING_PUNCT, OPENING_PUNCT = set("）)，,。.;；:：!！?？%°"), set("（(")
_NS_UNIT_FIX = re.compile(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)(mg/mL|mg/L|ug/mL|μg/mL|mM|μM|nM|nm|μm|mm|cm|mL|uL|μL|kg|g/L|kDa|kHz|MHz|Hz|min|ms|mol/L)\b")


def resolve_font(font_size: int, font_rules: dict[str, Any], text: str = ""):
    from PIL import ImageFont  # type: ignore
    has_cjk = bool(CJK_RE.search(text))
    keys = ("font_path", "cjk_font", "latin_font") if has_cjk else ("font_path", "latin_font", "cjk_font")
    preferred = [font_rules[k] for k in keys if isinstance(font_rules.get(k), str) and Path(font_rules[k]).is_file()]
    for cand in preferred + (itfc.CJK_FONT_CANDIDATES if has_cjk else itfc.LATIN_FONT_CANDIDATES) + itfc.FONT_CANDIDATES:
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, font_size)
            except Exception:
                continue
    return ImageFont.load_default()

def measure_text(draw, text: str, font) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]

def _tokenize_scientific(text: str) -> list[str]:
    merged, carry = [], ""
    for tok in TOKEN_RE.findall(text):
        if tok in OPENING_PUNCT:
            carry += tok
            continue
        if carry and not tok.isspace():
            tok, carry = carry + tok, ""
        if merged and len(tok) == 1 and tok in CLOSING_PUNCT and not merged[-1].isspace():
            merged[-1] += tok
        else:
            merged.append(tok)
    return merged + ([carry] if carry else [])

def _wrap_tokens(text: str, width_fn: Callable[[str], float], max_w: float) -> list[str]:
    if not text or width_fn(text) <= max_w:
        return [text] if text else []
    lines, cur = [], ""
    for tok in _tokenize_scientific(text):
        if not cur and tok.isspace():
            continue
        cand = cur + tok
        if width_fn(cand.rstrip()) <= max_w or not cur:
            cur = cand
        else:
            if cur.strip():
                lines.append(cur.rstrip())
            cur = "" if tok.isspace() else tok.lstrip()
    return lines + ([cur.rstrip()] if cur.strip() else []) or [text]

def wrap_line(draw, text: str, font, max_w: int) -> list[str]:
    return _wrap_tokens(text, lambda s: float(measure_text(draw, s, font)[0]), float(max_w))

def fit_wrapped_text(draw, text: str, bbox: list[int], font_rules: dict[str, Any], init_size: int | None = None) -> tuple[list[str], int, Any, bool]:
    x1, y1, x2, y2 = bbox
    pad = int(font_rules.get("padding_px", 4))
    max_w, max_h, min_sz = max(12, (x2 - x1) - 2 * pad), max(10, (y2 - y1) - 2 * pad), int(font_rules.get("min_font_size", 10))
    max_sz = max(int(init_size or font_rules.get("max_font_size", min(36, max(14, int(max_h * 0.65))))), min_sz)
    best: tuple[list[str], int, Any, bool] = ([text], min_sz, resolve_font(min_sz, font_rules, text), False)
    for sz in range(max_sz, max(7, min_sz - 3) - 1, -1):
        fnt = resolve_font(sz, font_rules, text)
        wrapped = [ln for p in text.split("\n") for ln in wrap_line(draw, p, fnt, max_w)]
        line_h, spacing = measure_text(draw, "Ag中", fnt)[1], max(2, int(sz * 0.25))
        fits = max((measure_text(draw, ln, fnt)[0] for ln in wrapped), default=0) <= max_w and (len(wrapped) * line_h + max(0, len(wrapped) - 1) * spacing) <= max_h
        if sz >= min_sz or fits:
            best = (wrapped, sz, fnt, fits)
        if fits:
            return best
    return best

def normalize_scientific_text(text: str) -> tuple[str, list[str]]:
    if not text:
        return text, []
    notes, out = [], _NS_UNIT_FIX.sub(r"\1 \2", text)
    if out != text:
        notes.append("unit_space")
    prev, out = out, re.sub(r"([A-Za-z0-9])([\u4e00-\u9fff])", r"\1 \2", re.sub(r"([\u4e00-\u9fff])([A-Za-z0-9])", r"\1 \2", out))
    if out != prev:
        notes.append("cjk_ascii_space")
    prev = out
    out = re.sub(r"([\u4e00-\u9fff])\s*\(([^()\n]+)\)", r"\1（\2）", out)
    for hw, fw in ((",", "，"), (";", "；"), (":", "："), ("(", "（"), (")", "）")):
        out = re.sub(rf"([\u4e00-\u9fff])\s*{re.escape(hw)}\s*", rf"\1{fw}", out)
        out = re.sub(rf"\s*{re.escape(hw)}\s*([\u4e00-\u9fff])", rf"{fw}\1", out)
        if hw not in ("(", ")"):
            out = re.sub(rf"([A-Za-z0-9])\s*{re.escape(fw)}\s*([A-Za-z0-9])", rf"\1{hw} \2", out)
    if out != prev:
        notes.append("punctuation_width")
    prev, out = out, re.sub(r"(^|[\s(=])-(?=\d)", r"\1−", re.sub(r"(\b\d+(?:\.\d+)?)-(\d+(?:\.\d+)?\b)", r"\1–\2", out))
    if out != prev:
        notes.append("typographic_dash")
    return out, notes

def ensure_bilingual_font_stack(cur_family: str, font_rules: dict[str, Any], lang_policy: str, text: str) -> str:
    if not (lang_policy in ("zh", "bilingual") or CJK_RE.search(text)):
        return cur_family or "Arial, Helvetica, sans-serif"
    custom = font_rules.get("font_stack")
    base = [str(x).strip() for x in custom] if isinstance(custom, list) and custom else list(itfc.CJK_FALLBACK_STACK)
    existing = [s.strip() for s in cur_family.split(",") if s.strip()] if cur_family else []
    return ", ".join(dict.fromkeys(base + [s for s in existing if s.lower() not in ("helvetica", "times new roman")]))

def sample_border_bg(im, bbox: list[int]) -> tuple[int, ...]:
    w, h = im.size
    x1, y1, x2, y2 = max(0, bbox[0]), max(0, bbox[1]), min(w - 1, bbox[2]), min(h - 1, bbox[3])
    pts = [(xx, yy) for xx in range(x1, x2 + 1, max(1, (x2 - x1) // 16)) for yy in (max(0, y1 - 1), min(h - 1, y2 + 1))]
    pts += [(xx, yy) for yy in range(y1, y2 + 1, max(1, (y2 - y1) // 8)) for xx in (max(0, x1 - 1), min(w - 1, x2 + 1))]
    samples = [im.getpixel(p) for p in pts]
    return (255, 255, 255) if not samples else ((int(statistics.median(samples)),) if not isinstance(samples[0], tuple) else tuple(int(statistics.median([px[c] for px in samples])) for c in range(len(samples[0]))))

def parse_color(val: str | None, mode: str) -> Any:
    if not val or not val.strip().startswith("#") or len(val.strip()) != 7:
        return (20, 24, 31, 255) if mode == "RGBA" else (20, 24, 31)
    hx = val.strip()[1:]
    r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    return (r, g, b, 255) if mode == "RGBA" else (r, g, b)

def compute_outside_changed(base_im, out_im, boxes: list[list[int]]) -> int:
    from PIL import Image, ImageChops  # type: ignore
    w, h = base_im.size
    mask = Image.new("L", (w, h), 0)
    for b in boxes:
        if len(b) == 4:
            x1, y1 = max(0, min(w - 1, int(b[0]))), max(0, min(h - 1, int(b[1])))
            mask.paste(255, (x1, y1, max(x1 + 1, min(w, int(b[2]))), max(y1 + 1, min(h, int(b[3])))))
    dr, dg, db = ImageChops.difference(base_im.convert("RGB"), out_im.convert("RGB")).split()
    any_diff = ImageChops.lighter(dr, ImageChops.lighter(dg, db)).point(lambda v: 255 if v > 0 else 0)
    return ImageChops.darker(any_diff, ImageChops.invert(mask)).histogram()[255]


def _make_record(pid: str, action: str, orig: str, target: str, bbox: list[int], wrapped: list[str], sz: int, ff: str, notes: list[str], fits: bool, in_bounds: bool, matched: bool = True) -> dict[str, Any]:
    ok = matched and fits and in_bounds
    return {"id": pid, "action": action, "original_text": orig, "target_text": target, "bbox": bbox, "wrapped_lines": wrapped, "font_size": sz, "font_family": ff, "estimated_width": max((itfc.estimate_text_width(ln, float(sz or 12)) for ln in wrapped), default=0.0), "normalizations": notes, "fits_bbox": fits, "in_canvas_bounds": in_bounds, "collision_free": ok, "verified": ok}


def apply_raster_plan(png_path: Path, plan: dict[str, Any], font_rules: dict[str, Any], out_png: Path) -> tuple[list[dict[str, Any]], int]:
    from PIL import Image, ImageDraw  # type: ignore
    with Image.open(png_path) as raw:
        orig = raw.convert("RGBA") if raw.mode not in ("RGB", "RGBA") else raw.copy()
    im, w, h = orig.copy(), *orig.size
    draw, mask, records = ImageDraw.Draw(im), Image.new("L", orig.size, 0), []
    lang_policy, auto_norm = str(plan.get("language_policy") or "preserve_original"), bool(plan.get("normalize_typography", False))

    for idx, p in enumerate(plan.get("patches") or []):
        pid, action = str(p.get("id") or f"L{idx+1}"), str(p.get("action") or "replace").lower()
        orig_txt, target = str(p.get("original_text") or ""), str(p.get("target_text") or "")
        norm_notes: list[str] = []
        if action != "delete" and (auto_norm or p.get("normalize_typography") or action in ("normalize", "typography_fix")):
            target, norm_notes = normalize_scientific_text(target or orig_txt)
        bbox = [int(v) for v in (p.get("bbox") or [0, 0, 120, 32])]
        x1, y1, x2, y2 = bbox
        in_bounds = (0 <= x1 < x2 <= w) and (0 <= y1 < y2 <= h)
        mask.paste(255, (max(0, min(w - 1, x1)), max(0, min(h - 1, y1)), max(1, min(w, x2)), max(1, min(h, y2))))
        draw.rectangle([x1, y1, x2, y2], fill=parse_color(p.get("bg_color"), im.mode) if p.get("bg_color") else sample_border_bg(orig, bbox))

        wrapped, used_sz, fits_bbox = [], 0, True
        if action != "delete" and target:
            wrapped, used_sz, fnt, fits_bbox = fit_wrapped_text(draw, target, bbox, font_rules, int(p["font_size"]) if p.get("font_size") else None)
            ink, line_h = parse_color(p.get("text_color") or font_rules.get("text_color"), im.mode), measure_text(draw, "Ag中", fnt)[1]
            spacing = max(2, int(used_sz * 0.25))
            cur_y = y1 + max(2, ((y2 - y1) - (len(wrapped) * line_h + max(0, len(wrapped) - 1) * spacing)) // 2)
            for ln in wrapped:
                lw, _ = measure_text(draw, ln, fnt)
                lx = x1 + int(font_rules.get("padding_px", 4)) if str(p.get("align") or "center") == "left" else x1 + max(2, ((x2 - x1) - lw) // 2)
                in_bounds = in_bounds and not (lx < 0 or lx + lw > w or cur_y < 0 or cur_y + line_h > h)
                draw.text((lx, cur_y), ln, fill=ink, font=fnt)
                cur_y += line_h + spacing
        ff = ensure_bilingual_font_stack(str(font_rules.get("font_family") or ""), font_rules, lang_policy, target)
        records.append(_make_record(pid, action, orig_txt, target, bbox, wrapped, used_sz, ff, norm_notes, fits_bbox, in_bounds))

    im = Image.composite(im, orig, mask)
    for i, r1 in enumerate(records):
        for r2 in records[i + 1 :]:
            b1, b2 = r1["bbox"], r2["bbox"]
            if b1[0] < b2[2] and b1[2] > b2[0] and b1[1] < b2[3] and b1[3] > b2[1]:
                r1["collision_free"] = r2["collision_free"] = False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png, format="PNG")
    return records, compute_outside_changed(orig, im, [r["bbox"] for r in records])
def _render_svg_pillow(root: ET.Element, out_png: Path, font_rules: dict[str, Any]) -> None:
    from PIL import Image, ImageDraw  # type: ignore
    cw, ch = [max(64, int(round(v))) for v in itfc._parse_svg_canvas(root)]
    im = Image.new("RGB", (cw, ch), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    for el in root.iter():
        tag = el.tag.split("}", 1)[-1].lower()
        if tag == "rect":
            x, y, w, h = int(itfc._num(el.attrib.get("x"))), int(itfc._num(el.attrib.get("y"))), int(itfc._num(el.attrib.get("width"))), int(itfc._num(el.attrib.get("height")))
            draw.rectangle([x, y, x + w, y + h], fill=parse_color(el.attrib.get("fill") or "#f2f7fc", "RGB"), outline=parse_color(el.attrib.get("stroke") or "#1e293b", "RGB"), width=max(1, int(itfc._num(el.attrib.get("stroke-width"), 1))))
        elif tag == "circle":
            cx, cy, r = itfc._num(el.attrib.get("cx")), itfc._num(el.attrib.get("cy")), itfc._num(el.attrib.get("r"), 10)
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=parse_color(el.attrib.get("fill") or "#e2e8f0", "RGB"), outline=(30, 41, 59))
        elif tag == "line":
            draw.line([itfc._num(el.attrib.get(k)) for k in ("x1", "y1", "x2", "y2")], fill=(51, 65, 85), width=2)
        elif tag == "text":
            fs, x0, cy = max(8, int(round(itfc._num(el.attrib.get("font-size"), 14)))), itfc._num(el.attrib.get("x")), itfc._num(el.attrib.get("y"), 14.0)
            tspans = [c for c in el if c.tag.split("}", 1)[-1].lower() == "tspan"]
            ink = parse_color(el.attrib.get("fill") or "#14181f", "RGB")
            for lx_s, dy_s, txt in ([(c.attrib.get("x"), c.attrib.get("dy"), c.text or "") for c in tspans] or [(None, None, el.text or "")]):
                if txt.strip():
                    cy += itfc._num(dy_s, fs * 1.2) if dy_s is not None else 0.0
                    draw.text((int(itfc._num(lx_s, x0) if lx_s is not None else x0), int(max(0, cy - fs * 0.85))), txt, fill=ink, font=resolve_font(fs, font_rules, txt))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png, format="PNG")

def apply_svg_plan(svg_path: Path, plan: dict[str, Any], work_svg: Path, out_png: Path, font_rules: dict[str, Any] | None = None, lang_policy: str = "preserve_original") -> list[dict[str, Any]]:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    frules, (cw, ch) = font_rules or {}, itfc._parse_svg_canvas(root)
    auto_norm, min_sz = bool(plan.get("normalize_typography", True)), float(frules.get("min_font_size", 9))
    ns_uri = root.tag.split("}", 1)[0][1:] if "}" in root.tag else ""
    tspan_tag = f"{{{ns_uri}}}tspan" if ns_uri else "tspan"
    text_els = [el for el in root.iter() if el.tag.split("}", 1)[-1].lower() == "text"]
    init_dom = itfc.inspect_svg_dom(svg_path)
    patched_ids = {str(p.get("id") or f"L{i+1}") for i, p in enumerate(plan.get("patches") or [])}
    placed_boxes = [list(ob) for ob in init_dom.get("obstacles", [])] + [list(t["bbox"]) for t in init_dom.get("texts", []) if t["id"] not in patched_ids]
    records: list[dict[str, Any]] = []
    for idx, p in enumerate(plan.get("patches") or []):
        pid, action = str(p.get("id") or f"L{idx+1}"), str(p.get("action") or "replace").lower()
        orig, target = str(p.get("original_text") or ""), str(p.get("target_text") or "")
        norm_notes: list[str] = []
        if action != "delete" and (auto_norm or p.get("normalize_typography") or action in ("normalize", "typography_fix")):
            target, norm_notes = normalize_scientific_text(target or orig)
        matched = next((el for el in text_els if el.attrib.get("id") == pid), None) or (next((el for el in text_els if orig in "".join(el.itertext())), None) if orig else None)
        used_sz = float(p.get("font_size") or (itfc._num(matched.attrib.get("font-size"), 14.0) if matched is not None else 14.0))
        ff_str = ensure_bilingual_font_stack(matched.attrib.get("font-family", "") if matched is not None else "", frules, lang_policy, target)
        wrapped, fits_bbox, in_bounds, bbox = target.splitlines() if target else [], matched is not None, True, [0, 0, 100, 30]
        if matched is not None:
            x, y = itfc._num(matched.attrib.get("x"), 20.0), itfc._num(matched.attrib.get("y"), 30.0)
            for c in list(matched):
                matched.remove(c)
            if action == "delete":
                matched.text, bbox = "", [int(x), int(y), int(x) + 10, int(y) + 10]
            else:
                eb = p.get("bbox")
                lim_w = (float(eb[2]) - float(eb[0])) if isinstance(eb, list) and len(eb) == 4 else (itfc._num(p.get("max_width")) or itfc._num(matched.attrib.get("data-max-width")) or itfc._num(matched.attrib.get("textLength")) or max(40.0, cw - x - 12.0))
                lim_h = (float(eb[3]) - float(eb[1])) if isinstance(eb, list) and len(eb) == 4 else max(24.0, ch - y)
                cur_sz = used_sz
                while cur_sz >= min_sz:
                    wrapped = [ln for para in target.split("\n") for ln in _wrap_tokens(para, lambda s, fs=cur_sz: itfc.estimate_text_width(s, fs), lim_w)]
                    if max((itfc.estimate_text_width(ln, cur_sz) for ln in wrapped), default=0.0) <= lim_w and len(wrapped) * cur_sz * 1.25 <= lim_h:
                        break
                    cur_sz -= 1.0
                used_sz = max(min_sz, cur_sz)
                wrapped = [ln for para in target.split("\n") for ln in _wrap_tokens(para, lambda s, fs=used_sz: itfc.estimate_text_width(s, fs), lim_w)]
                est_w = max((itfc.estimate_text_width(ln, used_sz) for ln in wrapped), default=0.0)
                bh = len(wrapped) * used_sz * 1.25
                anchor = (matched.attrib.get("text-anchor") or "start").lower()
                bx1 = x - est_w / 2.0 if anchor == "middle" else (x - est_w if anchor == "end" else x)
                by1 = y - used_sz * 0.85
                for _ in range(8):
                    hit = next((ob for ob in placed_boxes if bx1 < ob[2] and bx1 + est_w > ob[0] and by1 < ob[3] and by1 + bh > ob[1]), None)
                    if not hit or hit[3] + bh + 4.0 > ch:
                        break
                    shift = (hit[3] + 4.0) - by1
                    y, by1 = y + shift, by1 + shift
                matched.attrib.update({"y": str(round(y, 1)), "font-family": ff_str, "font-size": str(int(used_sz) if used_sz.is_integer() else round(used_sz, 1))})
                matched.attrib.pop("textLength", None) if len(wrapped) > 1 else None
                if len(wrapped) <= 1:
                    matched.text = wrapped[0] if wrapped else ""
                else:
                    matched.text = ""
                    for li, ln in enumerate(wrapped):
                        ET.SubElement(matched, tspan_tag, {"x": str(int(x) if x.is_integer() else x), "dy": "0" if li == 0 else str(round(used_sz * 1.25, 1))}).text = ln
                fits_bbox = est_w <= lim_w * 1.02 and bh <= lim_h + 2.0
                bbox = [int(round(bx1)), int(round(by1)), int(round(bx1 + est_w)), int(round(by1 + bh))]
                in_bounds = 0 <= bbox[0] and bbox[2] <= cw and 0 <= bbox[1] and bbox[3] <= ch
                placed_boxes.append([float(v) for v in bbox])
        records.append(_make_record(pid, action, orig, target, bbox, wrapped, int(round(used_sz)), ff_str, norm_notes, fits_bbox, in_bounds, matched is not None))
    work_svg.parent.mkdir(parents=True, exist_ok=True)
    work_svg.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
    overlap_ids = {ov["a"] for ov in itfc.inspect_svg_dom(work_svg).get("overlaps", [])} | {ov["b"] for ov in itfc.inspect_svg_dom(work_svg).get("overlaps", [])}
    for r in records:
        if r["id"] in overlap_ids:
            r["collision_free"] = r["verified"] = False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-f", "png", "-o", str(out_png), str(work_svg)], check=True)
    elif shutil.which("inkscape"):
        subprocess.run(["inkscape", str(work_svg), "--export-type=png", f"--export-filename={out_png}"], check=True)
    else:
        _render_svg_pillow(root, out_png, frules)
    return records


def _build_tables(records: list[dict[str, Any]], lang_policy: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    bi_table, trace = [], []
    for r in records:
        targ = r.get("target_text") or ""
        lines = [ln.strip() for ln in targ.splitlines() if ln.strip()]
        en_p = " / ".join(ln for ln in lines if not CJK_RE.search(ln)) if lang_policy == "bilingual" else (targ if lang_policy == "en" else r.get("original_text", ""))
        zh_p = " / ".join(ln for ln in lines if CJK_RE.search(ln)) if lang_policy == "bilingual" else (targ if lang_policy == "zh" else "")
        bi_table.append({"id": r["id"], "en": en_p, "zh": zh_p, "font_family": r.get("font_family", ""), "fits_bbox": r["fits_bbox"]})
        trace.append({"id": r["id"], "action": r["action"], "before": r["original_text"], "after": targ, "normalizations": r.get("normalizations") or [], "estimated_width": r.get("estimated_width", 0.0)})
    return bi_table, trace
def main() -> int:
    parser = argparse.ArgumentParser(description="Apply G04 text corrections and bilingual typography layout.")
    for f in ("--case-json", "--input-dir", "--plan-json", "--out-dir"):
        parser.add_argument(f, type=Path)
    args = parser.parse_args()

    info = itfc.inspect_case(args.case_json, args.input_dir)
    if info.get("corrupt_inputs"):
        print(json.dumps({"valid": False, "errors": info["corrupt_inputs"]}, ensure_ascii=False), file=sys.stderr)
        return 1
    case_root = Path(info["input_dir"])
    case_meta = itfc.load_case_meta(Path(info["case_json"]) if info.get("case_json") else None, case_root)
    case_id, assets = str(case_meta.get("case_id") or case_root.name), itfc.find_case_assets(case_root)
    font_rules = itfc.load_json_if(assets["font_rules"]) or {}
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
        print(f"Invalid edit_plan.json: {exc}", file=sys.stderr)
        return 1
    contract = case_meta.get("output_contract") or {}
    fig_name = str((contract.get("figure") or {}).get("value") or "figure.png") if isinstance(contract, dict) else "figure.png"
    labels_name = str((contract.get("labels_check") or {}).get("value") or "labels_check.json") if isinstance(contract, dict) else "labels_check.json"
    lang_policy = str(plan.get("language_policy") or info.get("language_policy") or "preserve_original")
    out_png, outside_changed, svg_rel = out_dir / fig_name, 0, (str(contract["figure_svg"]["value"]) if isinstance(contract, dict) and isinstance(contract.get("figure_svg"), dict) and contract["figure_svg"].get("value") else None)
    try:
        if assets["png"] and assets["png"].is_file():
            records, outside_changed = apply_raster_plan(assets["png"], plan, font_rules, out_png)
        elif assets["svg"] and assets["svg"].is_file():
            records = apply_svg_plan(assets["svg"], plan, (out_dir / svg_rel) if svg_rel else (work_dir / "figure.svg"), out_png, font_rules, lang_policy)
        else:
            print("Error: no original.png or SVG input found.", file=sys.stderr)
            return 1
    except Exception as exc:
        print(f"Error applying G04 edit plan: {exc}", file=sys.stderr)
        return 1
    bi_table, diff_trace = _build_tables(records, lang_policy)
    (work_dir / "bilingual_terms_table.json").write_text(json.dumps(bi_table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (work_dir / "typography_diff_trace.json").write_text(json.dumps(diff_trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / labels_name).write_text(json.dumps({"case_id": case_id, "language_policy": lang_policy, "patch_count": len(records), "outside_changed_pixels": outside_changed, "labels": records, "bilingual_table": bi_table, "diff_trace": diff_trace}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    passed = all(r["verified"] and r["collision_free"] for r in records) and outside_changed == 0
    result_payload = {
        "case_id": case_id, "status": "completed" if passed else "partial",
        "status_reason": f"Applied {len(records)} text patch(es) under language_policy={lang_policy} with outside_changed_pixels={outside_changed}.",
        "language_policy": lang_policy, "figure": fig_name, "labels_check": labels_name,
        "audit": {"passed": passed, "errors": [] if passed else ["Layout overflow/collision or outside drift detected"]},
        "result": {"language_policy": lang_policy, "patch_count": len(records), "outside_changed_pixels": outside_changed, "labels": records, "bilingual_table": bi_table, "diff_trace": diff_trace},
        "evidence": [{"element_id": "G04_LAYOUT_LOCK", "source_document_id": assets["png"].name if assets["png"] else "original.svg", "locator": "patches", "verbatim_excerpt": f"language_policy={lang_policy}, patches={len(records)}, outside_changed={outside_changed}"}],
        "uncertainties": [],
    }
    if svg_rel and assets["svg"] and assets["svg"].is_file():
        result_payload["figure_svg"] = svg_rel
    (out_dir / "result.json").write_text(json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result_payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
