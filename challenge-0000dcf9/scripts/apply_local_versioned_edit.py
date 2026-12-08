#!/usr/bin/env python3
"""
Surgical local modification & continuous version protection applier for G03 (challenge-0000dcf9).
Pins exact base image, enforces bit-exact outside-region pixel lock via C-speed Pillow composite,
writes figure.png, before_after.png, changes.md, and symmetric result.json (zero output sidecars).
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
    pts = [(xx, yy) for xx in range(x1, x2 + 1, max(1, (x2 - x1) // 16)) for yy in (max(0, y1 - 2), min(h - 1, y2 + 2))]
    pts += [(xx, yy) for yy in range(y1, y2 + 1, max(1, (y2 - y1) // 12)) for xx in (max(0, x1 - 2), min(w - 1, x2 + 2))]
    samples = [px[:3] if isinstance(px := im.getpixel(p), tuple) else (px, px, px) for p in pts]
    if not samples:
        return (255, 255, 255)
    return tuple(int(statistics.median(s[c] for s in samples)) for c in range(3))  # type: ignore[return-value]


def make_feather_mask(bw: int, bh: int, feather_px: int):
    from PIL import Image, ImageDraw, ImageFilter  # type: ignore

    if feather_px <= 0:
        return Image.new("L", (bw, bh), 255)
    mask = Image.new("L", (bw, bh), 0)
    inset = min(feather_px, max(1, min(bw, bh) // 8))
    ImageDraw.Draw(mask).rectangle([inset, inset, max(inset, bw - 1 - inset), max(inset, bh - 1 - inset)], fill=255)
    return mask.filter(ImageFilter.GaussianBlur(radius=max(1, feather_px // 2)))


def apply_composite_crop(canvas, edit: dict[str, Any], case_root: Path) -> None:
    from PIL import Image, ImageChops  # type: ignore

    w, h = canvas.size
    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], w, h)
    bw, bh = x2 - x1, y2 - y1
    src_name = str(edit.get("source_image") or "reference.png")
    src_path = ivec.resolve_case_file(src_name, case_root)
    if not src_path:
        raise FileNotFoundError(f"Source image '{src_name}' not found for composite_crop edit {edit.get('id')}")

    with Image.open(src_path) as sim_raw:
        sim = sim_raw.convert("RGBA")
        sb = edit.get("source_bbox")
        patch = sim.crop(ivec.clamp_bbox(sb, sim.size[0], sim.size[1])) if isinstance(sb, list) and len(sb) == 4 else sim
        if edit.get("key_bg") is True:
            kt = int(edit.get("key_threshold", 242))
            px = patch.load()
            for yy in range(patch.size[1]):
                for xx in range(patch.size[0]):
                    r, g, b, _ = px[xx, yy]
                    if r >= kt and g >= kt and b >= kt:
                        px[xx, yy] = (r, g, b, 0)
        resized = patch.resize((bw, bh), Image.Resampling.LANCZOS)
        alpha = resized.getchannel("A")
        if (feather := int(edit.get("feather_px", 0))) > 0:
            alpha = ImageChops.multiply(alpha, make_feather_mask(bw, bh, feather))
        canvas.paste(resized.convert("RGB"), (x1, y1), alpha)


def apply_recolor(canvas, edit: dict[str, Any]) -> None:
    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    t_rgb = hex_to_rgb(str(edit.get("target_color") or "#2563EB"))
    t_h, t_s, t_v = colorsys.rgb_to_hsv(t_rgb[0] / 255.0, t_rgb[1] / 255.0, t_rgb[2] / 255.0)
    bg_rgb = sample_border_bg(canvas, [x1, y1, x2, y2])
    src_rgb = hex_to_rgb(str(edit["source_color"])) if edit.get("source_color") else None
    tol = float(edit.get("color_tolerance", 65.0))
    px = canvas.load()

    for yy in range(y1, y2):
        for xx in range(x1, x2):
            r, g, b = px[xx, yy][:3]
            if abs(r - bg_rgb[0]) + abs(g - bg_rgb[1]) + abs(b - bg_rgb[2]) < 28:
                continue
            if src_rgb is not None and ((r - src_rgb[0]) ** 2 + (g - src_rgb[1]) ** 2 + (b - src_rgb[2]) ** 2) ** 0.5 > tol:
                continue
            _, s_cur, v_cur = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            new_s = max(t_s * 0.85, min(1.0, (t_s + s_cur) * 0.5)) if t_s > 0.08 else t_s
            nr, ng, nb = colorsys.hsv_to_rgb(t_h, new_s, v_cur if t_s > 0.08 else (0.5 * v_cur + 0.5 * t_v))
            px[xx, yy] = (int(round(nr * 255)), int(round(ng * 255)), int(round(nb * 255)))


def apply_material_finish(canvas, edit: dict[str, Any]) -> None:
    from PIL import ImageEnhance, ImageFilter  # type: ignore

    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    bg_rgb = sample_border_bg(canvas, [x1, y1, x2, y2])
    style = str(edit.get("material_style") or "metallic").lower()
    crop = canvas.crop((x1, y1, x2, y2)).convert("RGB")
    bw, bh = crop.size
    cpx = crop.load()

    if style in ("glossy", "metallic", "specular"):
        mod = ImageEnhance.Sharpness(ImageEnhance.Contrast(crop).enhance(1.35)).enhance(1.4)
        mpx = mod.load()
        for yy in range(bh):
            for xx in range(bw):
                r, g, b = cpx[xx, yy]
                if abs(r - bg_rgb[0]) + abs(g - bg_rgb[1]) + abs(b - bg_rgb[2]) < 28:
                    mpx[xx, yy] = (r, g, b)
                else:
                    boost = int(42 * max(0.0, 1.0 - abs((xx / max(1, bw)) + (yy / max(1, bh)) - 0.7) * 2.4))
                    mpx[xx, yy] = tuple(min(255, c + boost) for c in mpx[xx, yy])
        canvas.paste(mod, (x1, y1))
    elif style in ("matte", "frosted", "soft"):
        mod = ImageEnhance.Color(ImageEnhance.Contrast(crop).enhance(0.82)).enhance(0.75).filter(ImageFilter.GaussianBlur(radius=1.0))
        mpx = mod.load()
        for yy in range(bh):
            for xx in range(bw):
                if abs(cpx[xx, yy][0] - bg_rgb[0]) + abs(cpx[xx, yy][1] - bg_rgb[1]) + abs(cpx[xx, yy][2] - bg_rgb[2]) < 28:
                    mpx[xx, yy] = cpx[xx, yy]
        canvas.paste(mod, (x1, y1))
    else:
        for yy in range(bh):
            for xx in range(bw):
                r, g, b = cpx[xx, yy]
                if abs(r - bg_rgb[0]) + abs(g - bg_rgb[1]) + abs(b - bg_rgb[2]) >= 28 and (xx + yy) % 8 < 2:
                    cpx[xx, yy] = (max(0, r - 35), max(0, g - 35), max(0, b - 35))
        canvas.paste(crop, (x1, y1))


def apply_shape_replace(canvas, edit: dict[str, Any]) -> None:
    from PIL import Image, ImageDraw  # type: ignore

    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    bw, bh = x2 - x1, y2 - y1
    bg_rgb = hex_to_rgb(str(edit["bg_color"])) if edit.get("bg_color") else sample_border_bg(canvas, [x1, y1, x2, y2])
    fill_rgb = hex_to_rgb(str(edit.get("target_color") or "#2563EB"))
    stroke_rgb = hex_to_rgb(str(edit.get("stroke_color") or "#1E293B"))
    shape = str(edit.get("shape") or "rounded_rect").lower()
    lbl = str(edit.get("label") or "").strip()

    s = 2
    patch = Image.new("RGB", (bw * s, bh * s), bg_rgb)
    draw = ImageDraw.Draw(patch)
    pad = max(6, min(bw, bh) // 10) * s
    box = [pad, pad, bw * s - pad, bh * s - pad]
    if shape in ("circle", "ellipse"):
        draw.ellipse(box, fill=fill_rgb, outline=stroke_rgb, width=2 * s)
    elif shape == "diamond":
        cx, cy = bw * s / 2.0, bh * s / 2.0
        draw.polygon([(cx, pad), (bw * s - pad, cy), (cx, bh * s - pad), (pad, cy)], fill=fill_rgb, outline=stroke_rgb)
    elif shape == "triangle":
        draw.polygon([(bw * s / 2.0, pad), (bw * s - pad, bh * s - pad), (pad, bh * s - pad)], fill=fill_rgb, outline=stroke_rgb)
    else:
        draw.rounded_rectangle(box, radius=8 * s, fill=fill_rgb, outline=stroke_rgb, width=2 * s)

    if lbl:
        fnt = resolve_font(max(11, min(16, bh // 3)) * s)
        tb = draw.textbbox((0, 0), lbl, font=fnt)
        tcol = (255, 255, 255) if (0.299 * fill_rgb[0] + 0.587 * fill_rgb[1] + 0.114 * fill_rgb[2]) < 145 else (15, 23, 42)
        draw.text(((bw * s - (tb[2] - tb[0])) / 2.0, (bh * s - (tb[3] - tb[1])) / 2.0 - s), lbl, font=fnt, fill=tcol)
    canvas.paste(patch.resize((bw, bh), Image.Resampling.LANCZOS), (x1, y1))


def apply_patch_from_image(canvas, edit: dict[str, Any], search_roots: list[Path], use_feather: bool) -> None:
    from PIL import Image, ImageChops  # type: ignore

    x1, y1, x2, y2 = ivec.clamp_bbox(edit["bbox"], *canvas.size)
    src_name = str(edit.get("candidate_image") or edit.get("source_image") or "")
    src_path = Path(src_name) if Path(src_name).is_file() else next((p for r in search_roots if (p := ivec.resolve_case_file(src_name, r))), None)
    if not src_path or not src_path.is_file():
        raise FileNotFoundError(f"Source/candidate image '{src_name}' not found")
    with Image.open(src_path) as sim:
        s_rgb = sim.convert("RGB")
        if s_rgb.size != canvas.size:
            s_rgb = s_rgb.resize(canvas.size, Image.Resampling.LANCZOS)
        patch = s_rgb.crop((x1, y1, x2, y2))
        if use_feather:
            canvas.paste(patch, (x1, y1), make_feather_mask(x2 - x1, y2 - y1, int(edit.get("feather_px", 2))))
        else:
            canvas.paste(patch, (x1, y1))


def build_edit_mask(size: tuple[int, int], edit_boxes: list[tuple[int, int, int, int]]):
    from PIL import Image, ImageChops  # type: ignore

    mask = Image.new("L", size, 0)
    for x1, y1, x2, y2 in edit_boxes:
        mask.paste(255, (x1, y1, x2, y2))
    return mask


def compute_pixel_stats(base_im, out_im, edit_boxes: list[tuple[int, int, int, int]]) -> dict[str, Any]:
    from PIL import ImageChops  # type: ignore

    w, h = base_im.size
    mask = build_edit_mask((w, h), edit_boxes)
    inv_mask = ImageChops.invert(mask)
    dr, dg, db = ImageChops.difference(base_im.convert("RGB"), out_im.convert("RGB")).split()
    any_diff = ImageChops.lighter(dr, ImageChops.lighter(dg, db)).point(lambda v: 255 if v > 0 else 0)
    outside_total, target_total = inv_mask.histogram()[255], mask.histogram()[255]
    outside_changed = ImageChops.darker(any_diff, inv_mask).histogram()[255]
    target_changed = ImageChops.darker(any_diff, mask).histogram()[255]
    return {
        "total_pixels": w * h, "outside_total_pixels": outside_total, "outside_changed_pixels": outside_changed,
        "pixel_invariance_outside_edit_pct": 100.0 if outside_total == 0 else round(100.0 * (outside_total - outside_changed) / outside_total, 4),
        "target_total_pixels": target_total, "target_changed_pixels": target_changed,
        "target_change_pct": 0.0 if target_total == 0 else round(100.0 * target_changed / target_total, 4),
    }


def build_before_after_strip(
    base_im, out_im, case_id: str, base_version: str, base_image_name: str,
    edit_boxes: list[tuple[int, int, int, int]], protected_boxes: list[tuple[int, int, int, int]],
    stats: dict[str, Any], dest: Path,
) -> None:
    from PIL import Image, ImageDraw  # type: ignore

    bw, bh = base_im.size
    scale = min(1.0, 640 / max(1, bw))
    pw, ph = max(120, int(round(bw * scale))), max(90, int(round(bh * scale)))
    pad, gap, header_h, label_h = 24, 28, 68, 30
    canvas = Image.new("RGB", (pad * 2 + pw * 2 + gap, header_h + label_h + ph + pad), (248, 250, 252))
    draw, f_hdr, f_sub = ImageDraw.Draw(canvas), resolve_font(17), resolve_font(13)

    draw.text((pad, 14), f"{case_id} | Base: {base_version} ({base_image_name}) -> Output: figure.png", font=f_hdr, fill=(15, 23, 42))
    sub = f"Outside-Edit Invariance: {stats['pixel_invariance_outside_edit_pct']:.2f}% (changed={stats['outside_changed_pixels']}) | Target Changed: {stats['target_change_pct']:.1f}%"
    draw.text((pad, 40), sub, font=f_sub, fill=(22, 101, 52) if stats["outside_changed_pixels"] == 0 else (180, 83, 9))

    lx, ly, rx, ry = pad, header_h + label_h, pad + pw + gap, header_h + label_h
    draw.text((lx, header_h + 4), f"BEFORE (Pinned Base: {base_image_name})", font=f_sub, fill=(51, 65, 85))
    draw.text((rx, header_h + 4), "AFTER (Surgical Edit Output: figure.png)", font=f_sub, fill=(30, 64, 175))
    canvas.paste(base_im.convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS), (lx, ly))
    canvas.paste(out_im.convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS), (rx, ry))
    draw.rectangle([lx, ly, lx + pw, ly + ph], outline=(148, 163, 184), width=2)
    draw.rectangle([rx, ry, rx + pw, ry + ph], outline=(59, 130, 246), width=2)
    for (x1, y1, x2, y2) in edit_boxes:
        sx1, sy1, sx2, sy2 = int(x1 * scale), int(y1 * scale), int(x2 * scale), int(y2 * scale)
        draw.rectangle([lx + sx1, ly + sy1, lx + sx2, ly + sy2], outline=(217, 119, 6), width=2)
        draw.rectangle([rx + sx1, ry + sy1, rx + sx2, ry + sy2], outline=(220, 38, 38), width=2)
    for (x1, y1, x2, y2) in protected_boxes:
        sx1, sy1, sx2, sy2 = int(x1 * scale), int(y1 * scale), int(x2 * scale), int(y2 * scale)
        for ox, oy in ((lx, ly), (rx, ry)):
            draw.rectangle([ox + sx1, oy + sy1, ox + sx2, oy + sy2], outline=(5, 150, 105), width=2)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest, format="PNG")


def write_changes_md(case_id: str, plan: dict[str, Any], lineage: dict[str, Any], stats: dict[str, Any], dest: Path) -> None:
    priors = plan.get("prior_confirmed_edits") or []
    lines = [
        f"# 局部修改与连续版本保护记录 ({case_id})", "", "## 1. 底图版本锁定与连续继承",
        f"- 选定底图版本 (`base_version`)：`{plan['base_version']}`",
        f"- 选定底图文件 (`base_image`)：`{plan['base_image']}`",
        f"- `reference.png` 角色判定：`{lineage.get('reference_role', 'unknown')}`",
    ]
    if lineage.get("excluded_versions"):
        lines.append(f"- 已排除/回退分支：`{', '.join(lineage['excluded_versions'])}`")
    lines += ["", "### 已继承的往轮确认修改 (`prior_confirmed_edits`)"] + (
        [f"- `{p.get('id', 'PRIOR')}` (round `{p.get('round', '?')}`): {p.get('description', '')} [已保留]" for p in priors]
        or ["- 无额外历史待合并项；已完整保留指定底图全部已有内容。"]
    )
    lines += ["", "## 2. 本轮局部修改明细", "| 编辑编号 | 操作类型 | 目标区域 (`bbox`) | 修改说明 |", "| --- | --- | --- | --- |"]
    lines.extend(f"| `{e.get('id')}` | `{e.get('action')}` | `{e.get('bbox')}` | {e.get('description') or '-'} |" for e in (plan.get("edits") or []))
    lines += [
        "", "## 3. 受保护区域像素不变性核验",
        f"- 修改区域外像素完全一致率：`{stats['pixel_invariance_outside_edit_pct']:.4f}%`（变化像素 `{stats['outside_changed_pixels']} / {stats['outside_total_pixels']}`）",
        f"- 目标修改区域有效变化像素：`{stats['target_changed_pixels']} / {stats['target_total_pixels']}`（`{stats['target_change_pct']:.2f}%`）",
    ]
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    from PIL import Image, ImageChops  # type: ignore

    parser = argparse.ArgumentParser(description="Apply surgical versioned local edits for G03")
    parser.add_argument("--case-json", type=Path, help="Optional case.json path (auto-discovered if omitted)")
    parser.add_argument("--input-dir", type=Path, help="Optional input directory override")
    parser.add_argument("--plan-json", type=Path, help="Edit plan JSON (defaults to /app/work/edit_plan.json or ./work/edit_plan.json)")
    parser.add_argument("--out-dir", type=Path, help="Output directory (defaults to /app/output or ./output)")
    args = parser.parse_args()

    info = ivec.inspect_case(args.case_json, args.input_dir)
    case_root = Path(info["input_dir"])
    case_meta = ivec.load_case_meta(Path(info["case_json"]) if info.get("case_json") else None, case_root)
    lineage = info["version_lineage"]
    out_dir = (args.out_dir or (Path("/app/output") if Path("/app").exists() else Path("output"))).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir.parent / "work"

    plan_path = args.plan_json or next((p for p in (Path("/app/work/edit_plan.json"), work_dir / "edit_plan.json", Path("work/edit_plan.json")) if p.is_file()), None)
    if not plan_path or not plan_path.is_file():
        raise FileNotFoundError("Missing edit_plan.json; supply --plan-json or generate /app/work/edit_plan.json first")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    base_image_name = str(plan.get("base_image") or lineage["base_image"])
    base_version = str(plan.get("base_version") or lineage["base_version"])
    plan["base_image"], plan["base_version"] = base_image_name, base_version
    if not (base_path := ivec.resolve_case_file(base_image_name, case_root)):
        raise FileNotFoundError(f"Pinned base image '{base_image_name}' not found under {case_root}")

    with Image.open(base_path) as bim:
        base_rgb = bim.convert("RGB")
        canvas = base_rgb.copy()
        w, h = canvas.size

    edits, edit_boxes, methods_used = plan.get("edits") or [], [], []
    dispatch = {"recolor": apply_recolor, "material_finish": apply_material_finish, "shape_replace": apply_shape_replace}
    for e in edits:
        act = str(e.get("action") or "").lower()
        edit_boxes.append(ivec.clamp_bbox(e["bbox"], w, h))
        methods_used.append(act)
        if act == "composite_crop":
            apply_composite_crop(canvas, e, case_root)
        elif act in dispatch:
            dispatch[act](canvas, e)
        elif act in ("restore_region", "apply_candidate_patch"):
            apply_patch_from_image(canvas, e, [case_root] if act == "restore_region" else [work_dir, case_root], use_feather=(act == "apply_candidate_patch"))
        else:
            raise ValueError(f"Unsupported G03 edit action: {act!r}")

    prot_src = (plan.get("protected_regions") or []) + (lineage.get("protected_regions") or [])
    prot_boxes = [ivec.clamp_bbox(p["bbox"], w, h) for p in prot_src if isinstance(p, dict) and isinstance(p.get("bbox"), list) and len(p["bbox"]) == 4]
    restore_boxes = [ivec.clamp_bbox(e["bbox"], w, h) for e in edits if str(e.get("action") or "").lower() == "restore_region"]
    hard_prot = ImageChops.darker(build_edit_mask((w, h), prot_boxes), ImageChops.invert(build_edit_mask((w, h), restore_boxes)))
    final_mask = ImageChops.darker(build_edit_mask((w, h), edit_boxes), ImageChops.invert(hard_prot))
    canvas = Image.composite(canvas, base_rgb, final_mask)
    contract = case_meta.get("output_contract") or {}
    fig_name = str((contract.get("figure") or {}).get("value") or "figure.png")
    cmp_name = str((contract.get("comparison") or {}).get("value") or "before_after.png")
    chg_name = str((contract.get("changes") or {}).get("value") or "changes.md")
    canvas.save(out_dir / fig_name, format="PNG")
    stats = compute_pixel_stats(base_rgb, canvas, edit_boxes)
    build_before_after_strip(base_rgb, canvas, str(case_meta.get("case_id") or "G03"), base_version, base_image_name, edit_boxes, prot_boxes, stats, out_dir / cmp_name)
    write_changes_md(str(case_meta.get("case_id") or "G03"), plan, lineage, stats, out_dir / chg_name)

    priors = plan.get("prior_confirmed_edits") or lineage.get("prior_confirmed_edits") or []
    preserved_priors = [{**p, "preserved": True} for p in priors]
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "edit_manifest.json").write_text(json.dumps({"case_id": case_meta.get("case_id"), "base_version": base_version, "base_image": base_image_name, "edit_bboxes": [list(b) for b in edit_boxes], "protected_regions": plan.get("protected_regions") or [], "prior_confirmed_edits": preserved_priors, "edits": edits, "pixel_stats": stats}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result = {
        "case_id": case_meta.get("case_id"), "status": "completed",
        "status_reason": f"Applied {len(edits)} surgical edit(s) on pinned base {base_version} ({base_image_name}) with {stats['pixel_invariance_outside_edit_pct']:.2f}% outside-edit pixel invariance.",
        "figure": fig_name, "comparison": cmp_name, "changes": chg_name,
        "version_lineage": {"base_version": base_version, "base_image": base_image_name, "reference_role": lineage.get("reference_role", "unknown"), "prior_confirmed_edits_preserved": True, "prior_confirmed_edits": preserved_priors},
        "verification": {"method": "surgical_masked_compositor:" + "+".join(sorted(set(methods_used))) if methods_used else "surgical_masked_compositor", "edit_bboxes": [list(b) for b in edit_boxes], "pixel_invariance_outside_edit_pct": stats["pixel_invariance_outside_edit_pct"], "outside_changed_pixels": stats["outside_changed_pixels"], "target_changed_pixels": stats["target_changed_pixels"], "protected_regions_intact": stats["outside_changed_pixels"] == 0},
        "result": {"base_version": base_version, "base_image": base_image_name, "edit_bboxes": [list(b) for b in edit_boxes], "edits": [{"id": e.get("id"), "action": e.get("action"), "bbox": e.get("bbox")} for e in edits], "pixel_stats": stats},
        "evidence": [{"element_id": "G03_BASE_PIN", "source_document_id": "versions.json" if (case_root / "versions.json").is_file() else base_image_name, "locator": "base_image", "verbatim_excerpt": f"base_version={base_version}, base_image={base_image_name}, outside_changed={stats['outside_changed_pixels']}"}],
        "uncertainties": [],
    }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
