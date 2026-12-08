#!/usr/bin/env python3
"""Editable PPTX builder/adapter and preview renderer for challenge-20870c35."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from pptx import Presentation  # type: ignore
from pptx.util import Inches, Pt  # type: ignore

from deck_common import discover_input_dir, load_json, write_json


def choose_layout(prs: Presentation, requested_name: str, is_title_slide: bool = False):
    req = (requested_name or "").strip().lower()
    for lay in prs.slide_layouts:
        if lay.name.strip().lower() == req:
            return lay
    for lay in prs.slide_layouts:
        if req and req in lay.name.strip().lower():
            return lay
    if is_title_slide and len(prs.slide_layouts) > 0:
        return prs.slide_layouts[0]
    return prs.slide_layouts[1] if len(prs.slide_layouts) > 1 else prs.slide_layouts[0]


def _resolve_image(img_rel: Any, input_dir: Path) -> Path | None:
    if not img_rel:
        return None
    p = Path(str(img_rel))
    cand = p if p.is_absolute() else (input_dir / p)
    return cand if (cand.exists() and cand.is_file()) else None


def build_deck(plan: dict[str, Any], template_path: Path | None, input_dir: Path, out_pptx: Path) -> dict[str, Any]:
    if template_path and template_path.exists():
        prs = Presentation(str(template_path))
        if plan.get("clear_existing_slides", True):
            sld_id_lst = prs.slides._sldIdLst
            for sld_id in list(sld_id_lst):
                prs.part.drop_rel(sld_id.rId)
                sld_id_lst.remove(sld_id)
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

    sw, sh = prs.slide_width, prs.slide_height
    built_slides: list[dict[str, Any]] = []

    for idx, s in enumerate(plan.get("slides", []), start=1):
        layout = choose_layout(prs, str(s.get("layout_name", "")), is_title_slide=(idx == 1))
        slide = prs.slides.add_slide(layout)

        title_text = str(s.get("title") or f"Slide {idx}")
        is_backup = bool(s.get("is_backup")) or s.get("slide_role") == "backup_qa" or s.get("narrative_stage") == "backup_qa"
        if is_backup and not title_text.lower().startswith(("backup", "[backup")):
            title_text = f"[Backup Q&A] {title_text}"
        if slide.shapes.title:
            slide.shapes.title.text = title_text
        else:
            slide.shapes.add_textbox(int(sw * 0.05), int(sh * 0.04), int(sw * 0.9), int(sh * 0.11)).text_frame.text = title_text

        img_file = _resolve_image(s.get("image_path"), input_dir)
        body_ph = next((ph for ph in slide.placeholders if ph.placeholder_format.idx != 0 and ph.has_text_frame), None)

        bullets = [str(b) for b in s.get("on_slide_bullets", []) if str(b).strip()]
        claim = str(s.get("key_claim") or "").strip()
        strength = str(s.get("evidence_strength") or "").strip()
        lines = ([f"Claim{f' [{strength}]' if strength else ''}: {claim}"] if claim and idx > 1 else []) + bullets

        if body_ph is not None:
            if img_file is not None:
                orig_top, orig_h, orig_left, orig_w = body_ph.top, body_ph.height, body_ph.left, body_ph.width
                new_left = min(orig_left, int(sw * 0.05))
                body_ph.left, body_ph.top = new_left, max(orig_top, int(sh * 0.24))
                body_ph.width, body_ph.height = min(orig_w, int(sw * 0.60) - new_left), orig_h
            tf = body_ph.text_frame
            tf.clear()
            tf.word_wrap = True
            for b_i, line in enumerate(lines):
                p = tf.paragraphs[0] if b_i == 0 else tf.add_paragraph()
                p.text = line
                p.font.size = Pt(16 if b_i == 0 and claim and idx > 1 else 15)
        elif lines:
            tb_w = int(sw * (0.54 if img_file else 0.88))
            tf = slide.shapes.add_textbox(int(sw * 0.05), int(sh * 0.19), tb_w, int(sh * 0.68)).text_frame
            tf.word_wrap = True
            for b_i, line in enumerate(lines):
                p = tf.paragraphs[0] if b_i == 0 else tf.add_paragraph()
                p.text = f"• {line}"
                p.font.size = Pt(15)

        if img_file is not None:
            title_bottom = (slide.shapes.title.top + slide.shapes.title.height) if slide.shapes.title else int(sh * 0.16)
            pic_top = max(int(sh * 0.24), title_bottom + Inches(0.15))
            pic = slide.shapes.add_picture(str(img_file), int(sw * 0.62), pic_top, width=int(sw * 0.34))
            max_h = max(int(sh * 0.40), int(sh * 0.90) - pic_top)
            if pic.height > max_h:
                scale = max_h / pic.height
                pic.height = max_h
                pic.width = int(pic.width * scale)

        notes_text = str(s.get("speaker_notes") or "").strip()
        if notes_text:
            stage, alloc = s.get("narrative_stage"), s.get("allocated_minutes")
            prefix = f"[Stage: {stage} | Pacing: {alloc} min]\n" if (stage and alloc is not None) else ""
            slide.notes_slide.notes_text_frame.text = f"{prefix}{notes_text}"

        built_slides.append({
            "slide_number": idx,
            "assigned_layout": layout.name,
            "slide_role": s.get("slide_role", "backup_qa" if is_backup else "core_text"),
            "allocated_minutes": s.get("allocated_minutes"),
            "has_notes": bool(notes_text),
        })

    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))
    return {"pptx_path": str(out_pptx), "slide_count": len(prs.slides), "slides": built_slides}


def render_previews(pptx_path: Path, preview_dir: Path) -> dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    pdftoppm = shutil.which("pdftoppm")
    if not soffice:
        return {"render_status": "renderer_unavailable", "pdf_preview_path": None, "png_previews": [], "reason": "soffice/libreoffice binary not installed in runtime environment."}

    preview_dir.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(preview_dir), str(pptx_path)], capture_output=True, text=True, timeout=120, check=False)
        pdf_path = preview_dir / f"{pptx_path.stem}.pdf"
        if proc.returncode != 0 or not pdf_path.exists():
            return {"render_status": "render_failed", "pdf_preview_path": None, "png_previews": [], "reason": proc.stderr or proc.stdout or f"soffice exit {proc.returncode}"}
        pngs: list[str] = []
        if pdftoppm:
            p2 = subprocess.run([pdftoppm, "-png", "-r", "150", str(pdf_path), str(preview_dir / "slide")], capture_output=True, text=True, timeout=120, check=False)
            if p2.returncode == 0:
                pngs = [str(x) for x in sorted(preview_dir.glob("slide-*.png"))]
        return {"render_status": "rendered", "pdf_preview_path": str(pdf_path), "png_previews": pngs, "reason": "Rendered via soffice + pdftoppm."}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"render_status": "render_failed", "pdf_preview_path": None, "png_previews": [], "reason": str(exc)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build editable PPTX from slide_plan.json and render real previews.")
    parser.add_argument("--brief", default="")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--template-pptx", default="")
    parser.add_argument("--out-pptx", default="/app/output/presentation.pptx")
    parser.add_argument("--preview-dir", default="/app/output/previews")
    parser.add_argument("--render-report", default="")
    args = parser.parse_args()

    plan = load_json(Path(args.plan))
    brief = load_json(Path(args.brief)) if (args.brief and Path(args.brief).exists()) else {}
    in_dir = discover_input_dir(args.input_dir or brief.get("input_dir"))
    tpl = Path(args.template_pptx) if args.template_pptx else None
    if tpl is None and (tp := brief.get("constraints", {}).get("template_path")):
        cand = Path(tp)
        tpl = cand if cand.is_absolute() else (in_dir / cand)

    deck_info = build_deck(plan, tpl, in_dir, Path(args.out_pptx))
    render_info = render_previews(Path(args.out_pptx), Path(args.preview_dir))
    report = {**deck_info, **render_info}
    if args.render_report:
        write_json(Path(args.render_report), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
