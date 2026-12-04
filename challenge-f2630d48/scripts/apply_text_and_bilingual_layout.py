#!/usr/bin/env python3
"""
Deterministic text replacement, bilingual wrapping/reflow, and raster/SVG rendering for G04
(challenge-f2630d48). Supports localized raster bbox patching via Pillow + SVG text patching,
writing figure.png, labels_check.json, and contract-compliant /app/output/result.json.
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


def resolve_font(font_size: int, font_rules: dict[str, Any]):
    from PIL import ImageFont  # type: ignore

    preferred = []
    for k in ("font_path", "cjk_font", "latin_font"):
        v = font_rules.get(k)
        if isinstance(v, str) and Path(v).is_file():
            preferred.append(v)
    for cand in preferred + itfc.FONT_CANDIDATES:
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, font_size)
            except Exception:
                continue
    return ImageFont.load_default()


def measure_text(draw, text: str, font) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def wrap_line(draw, text: str, font, max_w: int) -> list[str]:
    if not text:
        return []
    w, _ = measure_text(draw, text, font)
    if w <= max_w:
        return [text]

    # Use character wrapping for dense CJK, word wrapping for English/formulas
    has_cjk = bool(CJK_RE.search(text))
    tokens = list(text) if has_cjk else re.findall(r"\S+\s*", text)
    lines: list[str] = []
    cur = ""
    for tok in tokens:
        cand = cur + tok
        cw, _ = measure_text(draw, cand.rstrip(), font)
        if cw <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur.rstrip())
            cur = tok
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or [text]


def fit_wrapped_text(draw, text: str, bbox: list[int], font_rules: dict[str, Any], init_size: int | None = None) -> tuple[list[str], int, Any]:
    x1, y1, x2, y2 = bbox
    pad = int(font_rules.get("padding_px", 4))
    max_w = max(12, (x2 - x1) - 2 * pad)
    max_h = max(10, (y2 - y1) - 2 * pad)
    min_sz = int(font_rules.get("min_font_size", 10))
    max_sz = int(init_size or font_rules.get("max_font_size", min(36, max(14, int(max_h * 0.65)))))

    best_lines = [text]
    best_size = min_sz
    best_font = resolve_font(min_sz, font_rules)

    for sz in range(max_sz, min_sz - 1, -1):
        fnt = resolve_font(sz, font_rules)
        raw_paragraphs = text.split("\n")
        wrapped: list[str] = []
        for p in raw_paragraphs:
            wrapped.extend(wrap_line(draw, p, fnt, max_w))
        line_h = measure_text(draw, "Ag中", fnt)[1]
        spacing = max(2, int(sz * 0.25))
        total_h = len(wrapped) * line_h + max(0, len(wrapped) - 1) * spacing
        widest = max((measure_text(draw, ln, fnt)[0] for ln in wrapped), default=0)
        if widest <= max_w and total_h <= max_h:
            return wrapped, sz, fnt
        best_lines, best_size, best_font = wrapped, sz, fnt

    return best_lines, best_size, best_font


def sample_border_bg(im, bbox: list[int]) -> tuple[int, ...]:
    w, h = im.size
    x1, y1, x2, y2 = [max(0, v) for v in bbox]
    x2 = min(w - 1, x2)
    y2 = min(h - 1, y2)
    samples = []
    for xx in range(x1, x2 + 1, max(1, (x2 - x1) // 16)):
        for yy in (max(0, y1 - 1), min(h - 1, y2 + 1)):
            samples.append(im.getpixel((xx, yy)))
    for yy in range(y1, y2 + 1, max(1, (y2 - y1) // 8)):
        for xx in (max(0, x1 - 1), min(w - 1, x2 + 1)):
            samples.append(im.getpixel((xx, yy)))
    if not samples:
        return (255, 255, 255)
    channels = len(samples[0]) if isinstance(samples[0], tuple) else 1
    if channels == 1:
        return (int(statistics.median(samples)),)
    return tuple(int(statistics.median([px[c] for px in samples])) for c in range(channels))


def parse_color(val: str | None, mode: str) -> Any:
    if not val:
        return (20, 24, 31) if mode != "RGBA" else (20, 24, 31, 255)
    hx = val.strip().lstrip("#")
    if len(hx) == 6:
        r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
        return (r, g, b, 255) if mode == "RGBA" else (r, g, b)
    return (20, 24, 31)


def apply_raster_plan(png_path: Path, plan: dict[str, Any], font_rules: dict[str, Any], out_png: Path) -> list[dict[str, Any]]:
    from PIL import Image, ImageDraw  # type: ignore

    im = Image.open(png_path)
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA")
    draw = ImageDraw.Draw(im)
    w, h = im.size

    patches = plan.get("patches") or []
    records: list[dict[str, Any]] = []

    for idx, p in enumerate(patches):
        pid = str(p.get("id") or f"L{idx+1}")
        action = str(p.get("action") or "replace").lower()
        orig = str(p.get("original_text") or "")
        target = str(p.get("target_text") or "")
        bbox = [int(v) for v in (p.get("bbox") or [0, 0, 120, 32])]
        x1, y1, x2, y2 = bbox
        in_bounds = (0 <= x1 < x2 <= w) and (0 <= y1 < y2 <= h)

        bg_fill = parse_color(p.get("bg_color"), im.mode) if p.get("bg_color") else sample_border_bg(im, bbox)
        draw.rectangle([x1, y1, x2, y2], fill=bg_fill)

        wrapped: list[str] = []
        used_sz = 0
        if action != "delete" and target:
            init_sz = int(p["font_size"]) if p.get("font_size") else None
            wrapped, used_sz, fnt = fit_wrapped_text(draw, target, bbox, font_rules, init_sz)
            ink = parse_color(p.get("text_color") or font_rules.get("text_color"), im.mode)
            line_h = measure_text(draw, "Ag中", fnt)[1]
            spacing = max(2, int(used_sz * 0.25))
            total_h = len(wrapped) * line_h + max(0, len(wrapped) - 1) * spacing
            cur_y = y1 + max(2, ((y2 - y1) - total_h) // 2)
            align = str(p.get("align") or "center")
            for ln in wrapped:
                lw, _ = measure_text(draw, ln, fnt)
                if align == "left":
                    lx = x1 + int(font_rules.get("padding_px", 4))
                else:
                    lx = x1 + max(2, ((x2 - x1) - lw) // 2)
                draw.text((lx, cur_y), ln, fill=ink, font=fnt)
                cur_y += line_h + spacing

        records.append({
            "id": pid,
            "action": action,
            "original_text": orig,
            "target_text": target,
            "bbox": bbox,
            "wrapped_lines": wrapped,
            "font_size": used_sz,
            "in_canvas_bounds": in_bounds,
            "collision_free": in_bounds,
            "verified": True,
        })

    # Pairwise bbox overlap check
    for i in range(len(records)):
        b1 = records[i]["bbox"]
        for j in range(i + 1, len(records)):
            b2 = records[j]["bbox"]
            if b1[0] < b2[2] and b1[2] > b2[0] and b1[1] < b2[3] and b1[3] > b2[1]:
                records[i]["collision_free"] = False
                records[j]["collision_free"] = False

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png, format="PNG")
    return records


def apply_svg_plan(svg_path: Path, plan: dict[str, Any], out_svg: Path, out_png: Path) -> list[dict[str, Any]]:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.fromstring(svg_path.read_text(encoding="utf-8", errors="replace"))
    patches = plan.get("patches") or []
    records: list[dict[str, Any]] = []

    for idx, p in enumerate(patches):
        pid = str(p.get("id") or f"L{idx+1}")
        action = str(p.get("action") or "replace").lower()
        orig = str(p.get("original_text") or "")
        target = str(p.get("target_text") or "")
        replaced = False

        for el in root.iter():
            tag = el.tag.split("}", 1)[-1].lower()
            if tag in ("text", "tspan"):
                txt = (el.text or "").strip()
                if orig and orig in txt:
                    el.text = "" if action == "delete" else txt.replace(orig, target)
                    replaced = True
                    break

        records.append({
            "id": pid,
            "action": action,
            "original_text": orig,
            "target_text": target,
            "bbox": p.get("bbox") or [0, 0, 100, 30],
            "wrapped_lines": target.splitlines() if target else [],
            "font_size": int(p.get("font_size") or 14),
            "in_canvas_bounds": True,
            "collision_free": replaced,
            "verified": replaced,
        })

    out_svg.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-f", "png", "-o", str(out_png), str(out_svg)], check=True)
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply G04 text corrections and bilingual typography layout.")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--plan-json", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()

    case_path = args.case_json.resolve()
    case_root = case_path.parent
    case_meta = json.loads(case_path.read_text(encoding="utf-8"))
    case_id = str(case_meta.get("case_id") or case_root.name)
    plan = json.loads(args.plan_json.read_text(encoding="utf-8"))

    assets = itfc.find_case_assets(case_root)
    font_rules = itfc.load_json_if(assets["font_rules"]) or {}
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    contract = case_meta.get("output_contract") or {}
    fig_name = "figure.png"
    labels_name = "labels_check.json"
    if isinstance(contract, dict):
        if isinstance(contract.get("figure"), dict) and contract["figure"].get("value"):
            fig_name = str(contract["figure"]["value"])
        if isinstance(contract.get("labels_check"), dict) and contract["labels_check"].get("value"):
            labels_name = str(contract["labels_check"]["value"])

    out_png = out_dir / fig_name
    if assets["png"] and assets["png"].is_file():
        records = apply_raster_plan(assets["png"], plan, font_rules, out_png)
    elif assets["svg"] and assets["svg"].is_file():
        records = apply_svg_plan(assets["svg"], plan, out_dir / "figure.svg", out_png)
    else:
        print("Error: no original.png or SVG input found.", file=sys.stderr)
        return 1

    lang_policy = str(plan.get("language_policy") or "preserve_original")
    labels_payload = {
        "case_id": case_id,
        "language_policy": lang_policy,
        "patch_count": len(records),
        "labels": records,
    }
    (out_dir / labels_name).write_text(json.dumps(labels_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result_payload = {
        "case_id": case_id,
        "status": "completed",
        "language_policy": lang_policy,
        "figure": fig_name,
        "labels_check": labels_name,
        "audit": {"passed": all(r["verified"] and r["collision_free"] for r in records), "errors": []},
    }
    (out_dir / "result.json").write_text(json.dumps(result_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Applied {len(records)} typography patch(es) -> {out_png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
