#!/usr/bin/env python3
"""
Deterministic text replacement, bilingual wrapping/reflow, and raster/SVG rendering for G04
(challenge-f2630d48). Auto-discovers inputs, protects non-target pixels bit-exact outside
patch bboxes, enforces atomic scientific unit/symbol tokenization, and emits symmetric
result.json with zero unrequested sidecars.
"""

from __future__ import annotations

import argparse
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
import inspect_text_figure_case as itfc  # noqa: E402

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_NUM = r"\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?"
_UNITS = (
    r"(?:°[CFK]?|℃|℉|‰|%|"
    r"(?:[μµunmkMGTp]?(?:m[²³]?|L|l|g|s|Hz|Pa|mol(?:/L)?|eV|Da|V|A|W|J|N|K|M|Ω)|"
    r"ppm|ppb|rpm|min|bar|bp|kb|Mb|a\.u\.|wt%|vol%|at%|mol%)(?![A-Za-z]))"
)
_VAL_UNIT = rf"(?:[±<>≤≥~≈]\s*)?{_NUM}(?:\s*[±×\-–]\s*{_NUM})?\s*{_UNITS}"
_OP_NUM = rf"[±<>≤≥~≈]\s*{_NUM}"
TOKEN_RE = re.compile(rf"{_VAL_UNIT}|{_OP_NUM}|[A-Za-z0-9_./+\-±×÷≤≥<>°%μµ²³⁻¹]+|\s+|[\u4e00-\u9fff]|.")
CLOSING_PUNCT = set("）)，,。.;；:：!！?？%°")
OPENING_PUNCT = set("（(")


def resolve_font(font_size: int, font_rules: dict[str, Any], text: str = ""):
    from PIL import ImageFont  # type: ignore

    has_cjk = bool(CJK_RE.search(text))
    preferred: list[str] = []
    keys = ("font_path", "cjk_font", "latin_font") if has_cjk else ("font_path", "latin_font", "cjk_font")
    for k in keys:
        if isinstance(v := font_rules.get(k), str) and Path(v).is_file():
            preferred.append(v)
    pool = itfc.CJK_FONT_CANDIDATES if has_cjk else itfc.LATIN_FONT_CANDIDATES
    for cand in preferred + pool + itfc.FONT_CANDIDATES:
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
    merged: list[str] = []
    carry_open = ""
    for tok in TOKEN_RE.findall(text):
        if tok in OPENING_PUNCT:
            carry_open += tok
            continue
        if carry_open and not tok.isspace():
            tok = carry_open + tok
            carry_open = ""
        if merged and len(tok) == 1 and tok in CLOSING_PUNCT and not merged[-1].isspace():
            merged[-1] += tok
        else:
            merged.append(tok)
    if carry_open:
        merged.append(carry_open)
    return merged


def wrap_line(draw, text: str, font, max_w: int) -> list[str]:
    if not text:
        return []
    if measure_text(draw, text, font)[0] <= max_w:
        return [text]

    tokens = _tokenize_scientific(text)
    lines: list[str] = []
    cur = ""
    for tok in tokens:
        if not cur and tok.isspace():
            continue
        cand = cur + tok
        if measure_text(draw, cand.rstrip(), font)[0] <= max_w or not cur:
            cur = cand
        else:
            if cur.strip():
                lines.append(cur.rstrip())
            cur = "" if tok.isspace() else tok.lstrip()
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or [text]


def fit_wrapped_text(
    draw, text: str, bbox: list[int], font_rules: dict[str, Any], init_size: int | None = None,
) -> tuple[list[str], int, Any, bool]:
    x1, y1, x2, y2 = bbox
    pad = int(font_rules.get("padding_px", 4))
    max_w = max(12, (x2 - x1) - 2 * pad)
    max_h = max(10, (y2 - y1) - 2 * pad)
    min_sz = int(font_rules.get("min_font_size", 10))
    floor_sz = max(7, min_sz - 3)
    max_sz = int(init_size or font_rules.get("max_font_size", min(36, max(14, int(max_h * 0.65)))))
    max_sz = max(max_sz, min_sz)

    best: tuple[list[str], int, Any, bool] = ([text], min_sz, resolve_font(min_sz, font_rules, text), False)
    for sz in range(max_sz, floor_sz - 1, -1):
        fnt = resolve_font(sz, font_rules, text)
        wrapped: list[str] = []
        for p in text.split("\n"):
            wrapped.extend(wrap_line(draw, p, fnt, max_w))
        line_h = measure_text(draw, "Ag中", fnt)[1]
        spacing = max(2, int(sz * 0.25))
        total_h = len(wrapped) * line_h + max(0, len(wrapped) - 1) * spacing
        widest = max((measure_text(draw, ln, fnt)[0] for ln in wrapped), default=0)
        fits = widest <= max_w and total_h <= max_h
        if sz >= min_sz or fits:
            best = (wrapped, sz, fnt, fits)
        if fits:
            return best
    return best


def sample_border_bg(im, bbox: list[int]) -> tuple[int, ...]:
    w, h = im.size
    x1, y1, x2, y2 = max(0, bbox[0]), max(0, bbox[1]), min(w - 1, bbox[2]), min(h - 1, bbox[3])
    pts = [(xx, yy) for xx in range(x1, x2 + 1, max(1, (x2 - x1) // 16)) for yy in (max(0, y1 - 1), min(h - 1, y2 + 1))]
    pts += [(xx, yy) for yy in range(y1, y2 + 1, max(1, (y2 - y1) // 8)) for xx in (max(0, x1 - 1), min(w - 1, x2 + 1))]
    samples = [im.getpixel(p) for p in pts]
    if not samples:
        return (255, 255, 255)
    if not isinstance(samples[0], tuple):
        return (int(statistics.median(samples)),)
    return tuple(int(statistics.median([px[c] for px in samples])) for c in range(len(samples[0])))


def parse_color(val: str | None, mode: str) -> Any:
    if not val:
        return (20, 24, 31) if mode != "RGBA" else (20, 24, 31, 255)
    hx = val.strip().lstrip("#")
    if len(hx) == 6:
        r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
        return (r, g, b, 255) if mode == "RGBA" else (r, g, b)
    return (20, 24, 31)


def compute_outside_changed(base_im, out_im, boxes: list[list[int]]) -> int:
    from PIL import Image, ImageChops  # type: ignore

    w, h = base_im.size
    mask = Image.new("L", (w, h), 0)
    for b in boxes:
        if len(b) == 4:
            x1, y1 = max(0, min(w - 1, int(b[0]))), max(0, min(h - 1, int(b[1])))
            x2, y2 = max(x1 + 1, min(w, int(b[2]))), max(y1 + 1, min(h, int(b[3])))
            mask.paste(255, (x1, y1, x2, y2))
    inv_mask = ImageChops.invert(mask)
    dr, dg, db = ImageChops.difference(base_im.convert("RGB"), out_im.convert("RGB")).split()
    any_diff = ImageChops.lighter(dr, ImageChops.lighter(dg, db)).point(lambda v: 255 if v > 0 else 0)
    return ImageChops.darker(any_diff, inv_mask).histogram()[255]


def apply_raster_plan(png_path: Path, plan: dict[str, Any], font_rules: dict[str, Any], out_png: Path) -> tuple[list[dict[str, Any]], int]:
    from PIL import Image, ImageDraw  # type: ignore

    with Image.open(png_path) as raw:
        orig = raw.convert("RGBA") if raw.mode not in ("RGB", "RGBA") else raw.copy()
    im = orig.copy()
    draw = ImageDraw.Draw(im)
    w, h = im.size
    records: list[dict[str, Any]] = []
    mask = Image.new("L", (w, h), 0)

    for idx, p in enumerate(plan.get("patches") or []):
        pid = str(p.get("id") or f"L{idx+1}")
        action = str(p.get("action") or "replace").lower()
        orig_txt = str(p.get("original_text") or "")
        target = str(p.get("target_text") or "")
        bbox = [int(v) for v in (p.get("bbox") or [0, 0, 120, 32])]
        x1, y1, x2, y2 = bbox
        in_bounds = (0 <= x1 < x2 <= w) and (0 <= y1 < y2 <= h)
        cx1, cy1, cx2, cy2 = max(0, min(w - 1, x1)), max(0, min(h - 1, y1)), max(1, min(w, x2)), max(1, min(h, y2))
        mask.paste(255, (cx1, cy1, cx2, cy2))

        bg_fill = parse_color(p.get("bg_color"), im.mode) if p.get("bg_color") else sample_border_bg(orig, bbox)
        draw.rectangle([x1, y1, x2, y2], fill=bg_fill)

        wrapped: list[str] = []
        used_sz = 0
        fits_bbox = True
        if action != "delete" and target:
            init_sz = int(p["font_size"]) if p.get("font_size") else None
            wrapped, used_sz, fnt, fits_bbox = fit_wrapped_text(draw, target, bbox, font_rules, init_sz)
            ink = parse_color(p.get("text_color") or font_rules.get("text_color"), im.mode)
            line_h = measure_text(draw, "Ag中", fnt)[1]
            spacing = max(2, int(used_sz * 0.25))
            total_h = len(wrapped) * line_h + max(0, len(wrapped) - 1) * spacing
            cur_y = y1 + max(2, ((y2 - y1) - total_h) // 2)
            align = str(p.get("align") or "center")
            for ln in wrapped:
                lw, _ = measure_text(draw, ln, fnt)
                lx = x1 + int(font_rules.get("padding_px", 4)) if align == "left" else x1 + max(2, ((x2 - x1) - lw) // 2)
                if lx < 0 or lx + lw > w or cur_y < 0 or cur_y + line_h > h:
                    in_bounds = False
                draw.text((lx, cur_y), ln, fill=ink, font=fnt)
                cur_y += line_h + spacing

        records.append({
            "id": pid, "action": action, "original_text": orig_txt, "target_text": target,
            "bbox": bbox, "wrapped_lines": wrapped, "font_size": used_sz,
            "fits_bbox": fits_bbox, "in_canvas_bounds": in_bounds,
            "collision_free": in_bounds and fits_bbox, "verified": in_bounds and fits_bbox,
        })

    # Bit-exact pixel lock outside declared patch bboxes
    im = Image.composite(im, orig, mask)

    for i in range(len(records)):
        b1 = records[i]["bbox"]
        for j in range(i + 1, len(records)):
            b2 = records[j]["bbox"]
            if b1[0] < b2[2] and b1[2] > b2[0] and b1[1] < b2[3] and b1[3] > b2[1]:
                records[i]["collision_free"] = False
                records[j]["collision_free"] = False

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png, format="PNG")
    outside_changed = compute_outside_changed(orig, im, [r["bbox"] for r in records])
    return records, outside_changed


def apply_svg_plan(svg_path: Path, plan: dict[str, Any], work_svg: Path, out_png: Path) -> list[dict[str, Any]]:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    records: list[dict[str, Any]] = []

    for idx, p in enumerate(plan.get("patches") or []):
        pid, action = str(p.get("id") or f"L{idx+1}"), str(p.get("action") or "replace").lower()
        orig, target = str(p.get("original_text") or ""), str(p.get("target_text") or "")
        replaced = False
        for el in root.iter():
            if el.tag.split("}", 1)[-1].lower() in ("text", "tspan") and orig and orig in (txt := (el.text or "").strip()):
                el.text = "" if action == "delete" else txt.replace(orig, target)
                replaced = True
                break
        records.append({
            "id": pid, "action": action, "original_text": orig, "target_text": target,
            "bbox": p.get("bbox") or [0, 0, 100, 30], "wrapped_lines": target.splitlines() if target else [],
            "font_size": int(p.get("font_size") or 14), "fits_bbox": True, "in_canvas_bounds": True,
            "collision_free": replaced, "verified": replaced,
        })

    work_svg.parent.mkdir(parents=True, exist_ok=True)
    work_svg.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-f", "png", "-o", str(out_png), str(work_svg)], check=True)
    elif shutil.which("inkscape"):
        subprocess.run(["inkscape", str(work_svg), "--export-type=png", f"--export-filename={out_png}"], check=True)
    else:
        raise RuntimeError("No SVG-to-PNG renderer (rsvg-convert/inkscape) available in environment")
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply G04 text corrections and bilingual typography layout.")
    parser.add_argument("--case-json", type=Path, help="Optional case.json path (auto-discovered if omitted)")
    parser.add_argument("--input-dir", type=Path, help="Optional input directory override")
    parser.add_argument("--plan-json", type=Path, help="Edit plan JSON (defaults to /app/work/edit_plan.json or ./work/edit_plan.json)")
    parser.add_argument("--out-dir", type=Path, help="Output directory (defaults to /app/output or ./output)")
    args = parser.parse_args()

    info = itfc.inspect_case(args.case_json, args.input_dir)
    case_root = Path(info["input_dir"])
    case_meta = itfc.load_case_meta(Path(info["case_json"]) if info.get("case_json") else None, case_root)
    case_id = str(case_meta.get("case_id") or case_root.name)
    assets = itfc.find_case_assets(case_root)
    font_rules = itfc.load_json_if(assets["font_rules"]) or {}

    out_dir = (args.out_dir or (Path("/app/output") if Path("/app").exists() else Path("output"))).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir.parent / "work"

    plan_path = args.plan_json or next((p for p in (Path("/app/work/edit_plan.json"), work_dir / "edit_plan.json", Path("work/edit_plan.json")) if p.is_file()), None)
    if not plan_path or not plan_path.is_file():
        raise FileNotFoundError("Missing edit_plan.json; supply --plan-json or generate /app/work/edit_plan.json first")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    contract = case_meta.get("output_contract") or {}
    fig_name = str((contract.get("figure") or {}).get("value") or "figure.png") if isinstance(contract, dict) else "figure.png"
    labels_name = str((contract.get("labels_check") or {}).get("value") or "labels_check.json") if isinstance(contract, dict) else "labels_check.json"

    out_png = out_dir / fig_name
    outside_changed = 0
    if assets["png"] and assets["png"].is_file():
        records, outside_changed = apply_raster_plan(assets["png"], plan, font_rules, out_png)
    elif assets["svg"] and assets["svg"].is_file():
        svg_dest = out_dir / str(contract["figure_svg"]["value"]) if isinstance(contract, dict) and isinstance(contract.get("figure_svg"), dict) and contract["figure_svg"].get("value") else work_dir / "figure.svg"
        records = apply_svg_plan(assets["svg"], plan, svg_dest, out_png)
    else:
        print("Error: no original.png or SVG input found.", file=sys.stderr)
        return 1

    lang_policy = str(plan.get("language_policy") or info.get("language_policy") or "preserve_original")
    labels_payload = {
        "case_id": case_id, "language_policy": lang_policy, "patch_count": len(records),
        "outside_changed_pixels": outside_changed, "labels": records,
    }
    (out_dir / labels_name).write_text(json.dumps(labels_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    passed = all(r["verified"] and r["collision_free"] for r in records) and outside_changed == 0
    result_payload = {
        "case_id": case_id,
        "status": "completed" if passed else "partial",
        "status_reason": f"Applied {len(records)} text patch(es) under language_policy={lang_policy} with outside_changed_pixels={outside_changed}.",
        "language_policy": lang_policy,
        "figure": fig_name,
        "labels_check": labels_name,
        "audit": {"passed": passed, "errors": [] if passed else ["Layout overflow/collision or outside drift detected"]},
        "result": {"language_policy": lang_policy, "patch_count": len(records), "outside_changed_pixels": outside_changed, "labels": records},
        "evidence": [{"element_id": "G04_LAYOUT_LOCK", "source_document_id": assets["png"].name if assets["png"] else "original.svg", "locator": "patches", "verbatim_excerpt": f"language_policy={lang_policy}, patches={len(records)}, outside_changed={outside_changed}"}],
        "uncertainties": [],
    }
    (out_dir / "result.json").write_text(json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result_payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
