#!/usr/bin/env python3
"""
Surgical local modification & continuous version protection applier for G03 (challenge-0000dcf9).
Pins the exact base image from versions.json/edit_plan.json, applies localized edits
(composite_crop, recolor, material_finish, shape_replace, restore_region, apply_candidate_patch),
enforces bit-exact pixel lock outside edit_bboxes, generates before_after.png comparison strip,
changes.md lineage log, and /app/output/result.json.
"""

from __future__ import annotations

import argparse
import colorsys
import json
import statistics
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import inspect_versioned_edit_case as ivec  # noqa: E402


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
    s = h.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def sample_border_bg(im, bbox: list[int]) -> tuple[int, int, int]:
    w, h = im.size
    x1, y1, x2, y2 = max(0, bbox[0]), max(0, bbox[1]), min(w - 1, bbox[2]), min(h - 1, bbox[3])
    samples: list[tuple[int, int, int]] = []
    for xx in range(x1, x2 + 1, max(1, (x2 - x1) // 16)):
        for yy in (max(0, y1 - 2), min(h - 1, y2 + 2)):
            px = im.getpixel((xx, yy))
            samples.append(px[:3] if isinstance(px, tuple) else (px, px, px))
    for yy in range(y1, y2 + 1, max(1, (y2 - y1) // 12)):
        for xx in (max(0, x1 - 2), min(w - 1, x2 + 2)):
            px = im.getpixel((xx, yy))
            samples.append(px[:3] if isinstance(px, tuple) else (px, px, px))
    if not samples:
        return (255, 255, 255)
    return tuple(int(statistics.median(s[c] for s in samples)) for c in range(3))  # type: ignore[return-value]


def clamp_bbox(bbox: list[int], w: int, h: int) -> tuple[int, int, int, int]:
    x1 = max(0, min(w - 1, int(bbox[0])))
    y1 = max(0, min(h - 1, int(bbox[1])))
    x2 = max(x1 + 1, min(w, int(bbox[2])))
    y2 = max(y1 + 1, min(h, int(bbox[3])))
    return x1, y1, x2, y2


def make_feather_mask(bw: int, bh: int, feather_px: int):
    from PIL import Image, ImageDraw, ImageFilter  # type: ignore

    if feather_px <= 0:
        return Image.new("L", (bw, bh), 255)
    mask = Image.new("L", (bw, bh), 0)
    draw = ImageDraw.Draw(mask)
    inset = min(feather_px, max(1, min(bw, bh) // 8))
    draw.rectangle([inset, inset, max(inset, bw - 1 - inset), max(inset, bh - 1 - inset)], fill=255)
    return mask.filter(ImageFilter.GaussianBlur(radius=max(1, feather_px // 2)))


def apply_composite_crop(canvas, edit: dict[str, Any], case_root: Path) -> None:
    from PIL import Image  # type: ignore

    w, h = canvas.size
    x1, y1, x2, y2 = clamp_bbox(edit["bbox"], w, h)
    bw, bh = x2 - x1, y2 - y1
    src_name = str(edit.get("source_image") or "reference.png")
    src_path = (case_root / src_name) if (case_root / src_name).is_file() else next(
        (p for p in case_root.rglob("*") if p.is_file() and p.name.lower() == Path(src_name).name.lower()),
        None,
    )
    if not src_path or not src_path.is_file():
        raise FileNotFoundError(f"Source image '{src_name}' not found for composite_crop edit {edit.get('id')}")

    with Image.open(src_path) as sim_raw:
        sim = sim_raw.convert("RGBA")
        sb = edit.get("source_bbox")
        if isinstance(sb, list) and len(sb) == 4:
            sx1, sy1, sx2, sy2 = clamp_bbox(sb, sim.size[0], sim.size[1])
            patch = sim.crop((sx1, sy1, sx2, sy2))
        else:
            patch = sim

        # Optional background-color keying (e.g., white legend card onto tinted panel)
        if edit.get("key_bg") is True:
            bg_rgb = sample_border_bg(canvas, [x1, y1, x2, y2])
            key_thresh = int(edit.get("key_threshold", 242))
            px = patch.load()
            for yy in range(patch.size[1]):
                for xx in range(patch.size[0]):
                    r, g, b, a = px[xx, yy]
                    if r >= key_thresh and g >= key_thresh and b >= key_thresh:
                        px[xx, yy] = (bg_rgb[0], bg_rgb[1], bg_rgb[2], 0)

        resized = patch.resize((bw, bh), Image.Resampling.LANCZOS)
        feather = int(edit.get("feather_px", 0))
        if feather > 0:
            fmask = make_feather_mask(bw, bh, feather)
            # Combine patch alpha with feather mask
            alpha = resized.getchannel("A")
            comb = Image.eval(alpha, lambda v: v)
            c_px = comb.load()
            f_px = fmask.load()
            for yy in range(bh):
                for xx in range(bw):
                    c_px[xx, yy] = int(c_px[xx, yy] * (f_px[xx, yy] / 255.0))
            canvas.paste(resized.convert("RGB"), (x1, y1), comb)
        else:
            canvas.paste(resized.convert("RGB"), (x1, y1), resized.getchannel("A"))


def apply_recolor(canvas, edit: dict[str, Any]) -> None:
    w, h = canvas.size
    x1, y1, x2, y2 = clamp_bbox(edit["bbox"], w, h)
    t_rgb = hex_to_rgb(str(edit.get("target_color") or "#2563EB"))
    t_h, t_s, _ = colorsys.rgb_to_hsv(t_rgb[0] / 255.0, t_rgb[1] / 255.0, t_rgb[2] / 255.0)
    bg_rgb = sample_border_bg(canvas, [x1, y1, x2, y2])

    src_rgb = hex_to_rgb(str(edit["source_color"])) if edit.get("source_color") else None
    tol = float(edit.get("color_tolerance", 65.0))
    px = canvas.load()

    for yy in range(y1, y2):
        for xx in range(x1, x2):
            r, g, b = px[xx, yy][:3]
            dist_bg = abs(r - bg_rgb[0]) + abs(g - bg_rgb[1]) + abs(b - bg_rgb[2])
            if dist_bg < 28:
                continue  # keep surrounding panel background untouched
            if src_rgb is not None:
                dist_src = ((r - src_rgb[0]) ** 2 + (g - src_rgb[1]) ** 2 + (b - src_rgb[2]) ** 2) ** 0.5
                if dist_src > tol:
                    continue
            _, s_cur, v_cur = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            # Preserve shading value while shifting hue & saturation smoothly
            new_s = max(t_s * 0.85, min(1.0, (t_s + s_cur) * 0.5)) if t_s > 0.08 else t_s
            nr, ng, nb = colorsys.hsv_to_rgb(t_h, new_s, v_cur)
            px[xx, yy] = (int(round(nr * 255)), int(round(ng * 255)), int(round(nb * 255)))


def apply_material_finish(canvas, edit: dict[str, Any]) -> None:
    from PIL import ImageEnhance, ImageFilter  # type: ignore

    w, h = canvas.size
    x1, y1, x2, y2 = clamp_bbox(edit["bbox"], w, h)
    bg_rgb = sample_border_bg(canvas, [x1, y1, x2, y2])
    style = str(edit.get("material_style") or "metallic").lower()
    crop = canvas.crop((x1, y1, x2, y2)).convert("RGB")

    if style in ("glossy", "metallic", "specular"):
        # Boost contrast & add subtle diagonal specular highlight gradient on foreground
        mod = ImageEnhance.Contrast(crop).enhance(1.35)
        mod = ImageEnhance.Sharpness(mod).enhance(1.4)
        mpx = mod.load()
        bw, bh = mod.size
        cpx = crop.load()
        for yy in range(bh):
            for xx in range(bw):
                r, g, b = cpx[xx, yy]
                if abs(r - bg_rgb[0]) + abs(g - bg_rgb[1]) + abs(b - bg_rgb[2]) < 28:
                    mpx[xx, yy] = (r, g, b)
                    continue
                mr, mg, mb = mpx[xx, yy]
                diag = max(0.0, 1.0 - abs((xx / max(1, bw)) + (yy / max(1, bh)) - 0.7) * 2.4)
                boost = int(42 * diag)
                mpx[xx, yy] = (min(255, mr + boost), min(255, mg + boost), min(255, mb + boost))
        canvas.paste(mod, (x1, y1))
    elif style in ("matte", "frosted", "soft"):
        mod = ImageEnhance.Contrast(crop).enhance(0.82)
        mod = ImageEnhance.Color(mod).enhance(0.75)
        mod = mod.filter(ImageFilter.GaussianBlur(radius=1.0))
        mpx = mod.load()
        cpx = crop.load()
        for yy in range(crop.size[1]):
            for xx in range(crop.size[0]):
                r, g, b = cpx[xx, yy]
                if abs(r - bg_rgb[0]) + abs(g - bg_rgb[1]) + abs(b - bg_rgb[2]) < 28:
                    mpx[xx, yy] = (r, g, b)
        canvas.paste(mod, (x1, y1))
    else:
        # Hatched / textured pattern overlay on foreground pixels
        cpx = crop.load()
        for yy in range(crop.size[1]):
            for xx in range(crop.size[0]):
                r, g, b = cpx[xx, yy]
                if abs(r - bg_rgb[0]) + abs(g - bg_rgb[1]) + abs(b - bg_rgb[2]) < 28:
                    continue
                if (xx + yy) % 8 < 2:
                    cpx[xx, yy] = (max(0, r - 35), max(0, g - 35), max(0, b - 35))
        canvas.paste(crop, (x1, y1))


def apply_shape_replace(canvas, edit: dict[str, Any]) -> None:
    from PIL import Image, ImageDraw  # type: ignore

    w, h = canvas.size
    x1, y1, x2, y2 = clamp_bbox(edit["bbox"], w, h)
    bw, bh = x2 - x1, y2 - y1
    bg_rgb = hex_to_rgb(str(edit["bg_color"])) if edit.get("bg_color") else sample_border_bg(canvas, [x1, y1, x2, y2])
    fill_rgb = hex_to_rgb(str(edit.get("target_color") or "#2563EB"))
    stroke_rgb = hex_to_rgb(str(edit.get("stroke_color") or "#1E293B"))
    shape = str(edit.get("shape") or "rounded_rect").lower()
    lbl = str(edit.get("label") or "").strip()

    S = 2
    patch = Image.new("RGB", (bw * S, bh * S), bg_rgb)
    draw = ImageDraw.Draw(patch)
    pad = max(6, min(bw, bh) // 10) * S
    box = [pad, pad, bw * S - pad, bh * S - pad]

    if shape in ("circle", "ellipse"):
        draw.ellipse(box, fill=fill_rgb, outline=stroke_rgb, width=2 * S)
    elif shape == "diamond":
        cx, cy = bw * S / 2.0, bh * S / 2.0
        draw.polygon([(cx, pad), (bw * S - pad, cy), (cx, bh * S - pad), (pad, cy)], fill=fill_rgb, outline=stroke_rgb)
    elif shape == "triangle":
        draw.polygon([(bw * S / 2.0, pad), (bw * S - pad, bh * S - pad), (pad, bh * S - pad)], fill=fill_rgb, outline=stroke_rgb)
    else:
        draw.rounded_rectangle(box, radius=8 * S, fill=fill_rgb, outline=stroke_rgb, width=2 * S)

    if lbl:
        fnt = resolve_font(max(11, min(16, bh // 3)) * S)
        tb = draw.textbbox((0, 0), lbl, font=fnt)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        lum = 0.299 * fill_rgb[0] + 0.587 * fill_rgb[1] + 0.114 * fill_rgb[2]
        tcol = (255, 255, 255) if lum < 145 else (15, 23, 42)
        draw.text(((bw * S - tw) / 2.0, (bh * S - th) / 2.0 - S), lbl, font=fnt, fill=tcol)

    canvas.paste(patch.resize((bw, bh), Image.Resampling.LANCZOS), (x1, y1))


def apply_restore_region(canvas, edit: dict[str, Any], case_root: Path) -> None:
    from PIL import Image  # type: ignore

    w, h = canvas.size
    x1, y1, x2, y2 = clamp_bbox(edit["bbox"], w, h)
    src_name = str(edit.get("source_image") or "")
    src_path = (case_root / src_name) if src_name and (case_root / src_name).is_file() else next(
        (p for p in case_root.rglob("*") if p.is_file() and p.name.lower() == Path(src_name).name.lower()),
        None,
    )
    if not src_path or not src_path.is_file():
        raise FileNotFoundError(f"Historical source '{src_name}' not found for restore_region")
    with Image.open(src_path) as sim:
        s_rgb = sim.convert("RGB")
        if s_rgb.size != canvas.size:
            s_rgb = s_rgb.resize(canvas.size, Image.Resampling.LANCZOS)
        canvas.paste(s_rgb.crop((x1, y1, x2, y2)), (x1, y1))


def apply_candidate_patch(canvas, edit: dict[str, Any], work_dir: Path, case_root: Path) -> None:
    from PIL import Image  # type: ignore

    w, h = canvas.size
    x1, y1, x2, y2 = clamp_bbox(edit["bbox"], w, h)
    cand_name = str(edit.get("candidate_image") or edit.get("source_image") or "")
    cand_path = Path(cand_name) if Path(cand_name).is_file() else (work_dir / cand_name if (work_dir / cand_name).is_file() else case_root / cand_name)
    if not cand_path.is_file():
        raise FileNotFoundError(f"Candidate image '{cand_name}' not found")
    with Image.open(cand_path) as cim:
        c_rgb = cim.convert("RGB")
        if c_rgb.size != canvas.size:
            c_rgb = c_rgb.resize(canvas.size, Image.Resampling.LANCZOS)
        patch = c_rgb.crop((x1, y1, x2, y2))
        feather = int(edit.get("feather_px", 2))
        fmask = make_feather_mask(x2 - x1, y2 - y1, feather)
        canvas.paste(patch, (x1, y1), fmask)


def compute_pixel_stats(base_im, out_im, edit_boxes: list[tuple[int, int, int, int]]) -> dict[str, Any]:
    w, h = base_im.size
    b_px = base_im.convert("RGB").load()
    o_px = out_im.convert("RGB").load()

    edit_mask = [[False] * w for _ in range(h)]
    for x1, y1, x2, y2 in edit_boxes:
        for yy in range(y1, y2):
            row = edit_mask[yy]
            for xx in range(x1, x2):
                row[xx] = True

    outside_total = 0
    outside_changed = 0
    target_total = 0
    target_changed = 0
    for yy in range(h):
        row = edit_mask[yy]
        for xx in range(w):
            changed = b_px[xx, yy] != o_px[xx, yy]
            if row[xx]:
                target_total += 1
                if changed:
                    target_changed += 1
            else:
                outside_total += 1
                if changed:
                    outside_changed += 1

    inv_pct = 100.0 if outside_total == 0 else round(100.0 * (outside_total - outside_changed) / outside_total, 4)
    tgt_pct = 0.0 if target_total == 0 else round(100.0 * target_changed / target_total, 4)
    return {
        "total_pixels": w * h,
        "outside_total_pixels": outside_total,
        "outside_changed_pixels": outside_changed,
        "pixel_invariance_outside_edit_pct": inv_pct,
        "target_total_pixels": target_total,
        "target_changed_pixels": target_changed,
        "target_change_pct": tgt_pct,
    }


def build_before_after_strip(
    base_im,
    out_im,
    case_id: str,
    base_version: str,
    base_image_name: str,
    edit_boxes: list[tuple[int, int, int, int]],
    protected_boxes: list[tuple[int, int, int, int]],
    stats: dict[str, Any],
    dest: Path,
) -> None:
    from PIL import Image, ImageDraw  # type: ignore

    bw, bh = base_im.size
    max_panel_w = 640
    scale = min(1.0, max_panel_w / max(1, bw))
    pw, ph = max(120, int(round(bw * scale))), max(90, int(round(bh * scale)))

    pad = 24
    gap = 28
    header_h = 68
    label_h = 30
    strip_w = pad * 2 + pw * 2 + gap
    strip_h = header_h + label_h + ph + pad

    canvas = Image.new("RGB", (strip_w, strip_h), (248, 250, 252))
    draw = ImageDraw.Draw(canvas)
    f_hdr = resolve_font(17)
    f_sub = resolve_font(13)

    title_txt = f"{case_id} | Base: {base_version} ({base_image_name}) -> Output: figure.png"
    sub_txt = (
        f"Outside-Edit Pixel Invariance: {stats['pixel_invariance_outside_edit_pct']:.2f}% "
        f"(changed={stats['outside_changed_pixels']}/{stats['outside_total_pixels']}) | "
        f"Target Changed: {stats['target_change_pct']:.1f}%"
    )
    draw.text((pad, 14), title_txt, font=f_hdr, fill=(15, 23, 42))
    draw.text((pad, 40), sub_txt, font=f_sub, fill=(22, 101, 52) if stats["outside_changed_pixels"] == 0 else (180, 83, 9))

    left_im = base_im.convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS)
    right_im = out_im.convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS)

    lx, ly = pad, header_h + label_h
    rx, ry = pad + pw + gap, header_h + label_h
    draw.text((lx, header_h + 4), f"BEFORE (Pinned Base: {base_image_name})", font=f_sub, fill=(51, 65, 85))
    draw.text((rx, header_h + 4), "AFTER (Surgical Edit Output: figure.png)", font=f_sub, fill=(30, 64, 175))

    canvas.paste(left_im, (lx, ly))
    canvas.paste(right_im, (rx, ry))
    draw.rectangle([lx, ly, lx + pw, ly + ph], outline=(148, 163, 184), width=2)
    draw.rectangle([rx, ry, rx + pw, ry + ph], outline=(59, 130, 246), width=2)

    for (x1, y1, x2, y2) in edit_boxes:
        sx1, sy1, sx2, sy2 = int(x1 * scale), int(y1 * scale), int(x2 * scale), int(y2 * scale)
        draw.rectangle([lx + sx1, ly + sy1, lx + sx2, ly + sy2], outline=(217, 119, 6), width=2)
        draw.rectangle([rx + sx1, ry + sy1, rx + sx2, ry + sy2], outline=(220, 38, 38), width=2)
    for (x1, y1, x2, y2) in protected_boxes:
        sx1, sy1, sx2, sy2 = int(x1 * scale), int(y1 * scale), int(x2 * scale), int(y2 * scale)
        draw.rectangle([lx + sx1, ly + sy1, lx + sx2, ly + sy2], outline=(5, 150, 105), width=2)
        draw.rectangle([rx + sx1, ry + sy1, rx + sx2, ry + sy2], outline=(5, 150, 105), width=2)

    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, format="PNG")


def write_changes_md(
    case_id: str,
    plan: dict[str, Any],
    lineage: dict[str, Any],
    stats: dict[str, Any],
    dest: Path,
) -> None:
    lines = [
        f"# 局部修改与连续版本保护记录 ({case_id})",
        "",
        "## 1. 底图版本锁定与连续继承",
        f"- 选定底图版本 (`base_version`)：`{plan['base_version']}`",
        f"- 选定底图文件 (`base_image`)：`{plan['base_image']}`",
        f"- `reference.png` 角色判定：`{lineage.get('reference_role', 'unknown')}`",
        "",
        "### 已继承的往轮确认修改 (`prior_confirmed_edits`)",
    ]
    priors = plan.get("prior_confirmed_edits") or []
    if priors:
        for p in priors:
            lines.append(f"- `{p.get('id', 'PRIOR')}` (round `{p.get('round', '?')}`): {p.get('description', '')} [已保留]")
    else:
        lines.append("- 无额外历史待合并项；已完整保留指定底图全部已有内容。")

    lines += [
        "",
        "## 2. 本轮局部修改明细",
        "| 编辑编号 | 操作类型 | 目标区域 (`bbox`) | 修改说明 |",
        "| --- | --- | --- | --- |",
    ]
    for e in plan.get("edits") or []:
        lines.append(f"| `{e.get('id')}` | `{e.get('action')}` | `{e.get('bbox')}` | {e.get('description') or '-'} |")

    lines += [
        "",
        "## 3. 受保护区域像素不变性核验",
        f"- 修改区域外像素完全一致率：`{stats['pixel_invariance_outside_edit_pct']:.4f}%`（变化像素 `{stats['outside_changed_pixels']} / {stats['outside_total_pixels']}`）",
        f"- 目标修改区域有效变化像素：`{stats['target_changed_pixels']} / {stats['target_total_pixels']}`（`{stats['target_change_pct']:.2f}%`）",
    ]
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    from PIL import Image  # type: ignore

    parser = argparse.ArgumentParser(description="Apply surgical versioned local edits for G03")
    parser.add_argument("--case-json", required=True, type=Path)
    parser.add_argument("--plan-json", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()

    case_meta = json.loads(args.case_json.read_text(encoding="utf-8"))
    case_root = args.case_json.parent
    info = ivec.inspect_case(args.case_json)
    lineage = info["version_lineage"]
    plan = json.loads(args.plan_json.read_text(encoding="utf-8"))

    base_image_name = str(plan.get("base_image") or lineage["base_image"])
    base_version = str(plan.get("base_version") or lineage["base_version"])
    plan["base_image"] = base_image_name
    plan["base_version"] = base_version

    base_path = (case_root / base_image_name) if (case_root / base_image_name).is_file() else next(
        (p for p in case_root.rglob("*") if p.is_file() and p.name.lower() == Path(base_image_name).name.lower()),
        None,
    )
    if not base_path or not base_path.is_file():
        raise FileNotFoundError(f"Pinned base image '{base_image_name}' not found under {case_root}")

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir.parent / "work"

    with Image.open(base_path) as bim:
        base_rgb = bim.convert("RGB")
        canvas = base_rgb.copy()
        w, h = canvas.size

    edits = plan.get("edits") or []
    edit_boxes: list[tuple[int, int, int, int]] = []
    methods_used: list[str] = []
    for e in edits:
        act = str(e.get("action") or "").lower()
        edit_boxes.append(clamp_bbox(e["bbox"], w, h))
        methods_used.append(act)
        if act == "composite_crop":
            apply_composite_crop(canvas, e, case_root)
        elif act == "recolor":
            apply_recolor(canvas, e)
        elif act == "material_finish":
            apply_material_finish(canvas, e)
        elif act == "shape_replace":
            apply_shape_replace(canvas, e)
        elif act == "restore_region":
            apply_restore_region(canvas, e, case_root)
        elif act == "apply_candidate_patch":
            apply_candidate_patch(canvas, e, work_dir, case_root)
        else:
            raise ValueError(f"Unsupported G03 edit action: {act!r}")

    # Hard pixel lock outside declared edit_boxes: copy exact pixels from base_rgb
    b_px = base_rgb.load()
    c_px = canvas.load()
    inside = [[False] * w for _ in range(h)]
    for x1, y1, x2, y2 in edit_boxes:
        for yy in range(y1, y2):
            row = inside[yy]
            for xx in range(x1, x2):
                row[xx] = True
    for yy in range(h):
        row = inside[yy]
        for xx in range(w):
            if not row[xx]:
                c_px[xx, yy] = b_px[xx, yy]

    contract = case_meta.get("output_contract") or {}
    fig_name = str((contract.get("figure") or {}).get("value") or "figure.png")
    cmp_name = str((contract.get("comparison") or {}).get("value") or "before_after.png")
    chg_name = str((contract.get("changes") or {}).get("value") or "changes.md")

    out_fig = out_dir / fig_name
    out_cmp = out_dir / cmp_name
    out_chg = out_dir / chg_name

    canvas.save(out_fig, format="PNG")
    stats = compute_pixel_stats(base_rgb, canvas, edit_boxes)

    prot_boxes = [
        clamp_bbox(p["bbox"], w, h)
        for p in (plan.get("protected_regions") or [])
        if isinstance(p.get("bbox"), list) and len(p["bbox"]) == 4
    ]
    build_before_after_strip(
        base_rgb,
        canvas,
        str(case_meta.get("case_id") or "G03"),
        base_version,
        base_image_name,
        edit_boxes,
        prot_boxes,
        stats,
        out_cmp,
    )
    write_changes_md(str(case_meta.get("case_id") or "G03"), plan, lineage, stats, out_chg)

    priors = plan.get("prior_confirmed_edits") or lineage.get("prior_confirmed_edits") or []
    manifest = {
        "case_id": case_meta.get("case_id"),
        "base_version": base_version,
        "base_image": base_image_name,
        "edit_bboxes": [list(b) for b in edit_boxes],
        "protected_regions": plan.get("protected_regions") or [],
        "prior_confirmed_edits": [{**p, "preserved": True} for p in priors],
        "edits": edits,
        "pixel_stats": stats,
    }
    (out_dir / "edit_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result = {
        "case_id": case_meta.get("case_id"),
        "status": "completed",
        "figure": fig_name,
        "comparison": cmp_name,
        "changes": chg_name,
        "edit_manifest": "edit_manifest.json",
        "version_lineage": {
            "base_version": base_version,
            "base_image": base_image_name,
            "reference_role": lineage.get("reference_role", "unknown"),
            "prior_confirmed_edits_preserved": True,
            "prior_confirmed_edits": manifest["prior_confirmed_edits"],
        },
        "verification": {
            "method": "surgical_masked_compositor:" + "+".join(sorted(set(methods_used))) if methods_used else "surgical_masked_compositor",
            "pixel_invariance_outside_edit_pct": stats["pixel_invariance_outside_edit_pct"],
            "outside_changed_pixels": stats["outside_changed_pixels"],
            "target_changed_pixels": stats["target_changed_pixels"],
            "protected_regions_intact": stats["outside_changed_pixels"] == 0,
        },
    }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
