#!/usr/bin/env python3
"""
Editable PPTX builder/adapter and preview renderer for challenge-20870c35.
Builds or adapts an editable .pptx from slide_plan.json + optional master template,
populates distinct speaker notes, embeds verified images cleanly, and attempts real
PDF/PNG preview rendering via soffice + pdftoppm without fabricating unavailable state.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from pptx import Presentation  # type: ignore
from pptx.util import Inches, Pt  # type: ignore


def choose_layout(prs: Presentation, requested_name: str, is_title_slide: bool = False):
    req_low = (requested_name or "").strip().lower()
    for lay in prs.slide_layouts:
        if lay.name.strip().lower() == req_low:
            return lay
    for lay in prs.slide_layouts:
        if req_low and req_low in lay.name.strip().lower():
            return lay
    if is_title_slide and len(prs.slide_layouts) > 0:
        return prs.slide_layouts[0]
    return prs.slide_layouts[1] if len(prs.slide_layouts) > 1 else prs.slide_layouts[0]


def build_deck(plan: dict[str, Any], template_path: Path | None, input_dir: Path, out_pptx: Path) -> dict[str, Any]:
    if template_path and template_path.exists():
        prs = Presentation(str(template_path))
        # Clear existing slides only if adapting from scratch rather than preserving starting deck
        if plan.get("clear_existing_slides", True):
            sld_id_lst = prs.slides._sldIdLst
            for sld_id in list(sld_id_lst):
                r_id = sld_id.rId
                prs.part.drop_rel(r_id)
                sld_id_lst.remove(sld_id)
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

    slides_data = plan.get("slides", [])
    built_slides: list[dict[str, Any]] = []

    for idx, s in enumerate(slides_data, start=1):
        layout = choose_layout(prs, str(s.get("layout_name", "")), is_title_slide=(idx == 1))
        slide = prs.slides.add_slide(layout)

        title_text = str(s.get("title") or f"Slide {idx}")
        is_backup = bool(s.get("is_backup")) or s.get("slide_role") == "backup_qa" or s.get("narrative_stage") == "backup_qa"
        if is_backup and not title_text.lower().startswith(("backup", "[backup")):
            title_text = f"[Backup Q&A] {title_text}"
        if slide.shapes.title:
            slide.shapes.title.text = title_text
        else:
            tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.3), Inches(12.0), Inches(0.8))
            tb.text_frame.text = title_text

        # Populate primary body placeholder or fallback textbox
        body_ph = None
        for ph in slide.placeholders:
            if ph.placeholder_format.idx != 0 and ph.has_text_frame:
                body_ph = ph
                break

        bullets = [str(b) for b in s.get("on_slide_bullets", []) if str(b).strip()]
        claim = str(s.get("key_claim") or "").strip()
        strength = str(s.get("evidence_strength") or "").strip()
        lines_to_render: list[str] = []
        if claim and idx > 1:
            tag = f" [{strength}]" if strength else ""
            lines_to_render.append(f"Claim{tag}: {claim}")
        lines_to_render.extend(bullets)

        if body_ph is not None:
            tf = body_ph.text_frame
            tf.clear()
            for b_i, line in enumerate(lines_to_render):
                p = tf.paragraphs[0] if b_i == 0 else tf.add_paragraph()
                p.text = line
                p.font.size = Pt(16 if b_i == 0 and claim and idx > 1 else 15)
        elif lines_to_render:
            tb = slide.shapes.add_textbox(Inches(0.7), Inches(1.4), Inches(7.2), Inches(5.0))
            tf = tb.text_frame
            tf.word_wrap = True
            for b_i, line in enumerate(lines_to_render):
                p = tf.paragraphs[0] if b_i == 0 else tf.add_paragraph()
                p.text = f"• {line}"
                p.font.size = Pt(15)

        # Optional image placement preserving aspect ratio
        img_rel = s.get("image_path")
        if img_rel:
            img_file = Path(img_rel) if Path(img_rel).is_absolute() else (input_dir / str(img_rel))
            if img_file.exists() and img_file.is_file():
                pic = slide.shapes.add_picture(str(img_file), Inches(8.2), Inches(1.5), width=Inches(4.4))
                if pic.height > Inches(4.8):
                    scale = Inches(4.8) / pic.height
                    pic.height = Inches(4.8)
                    pic.width = int(pic.width * scale)

        # Speaker notes (distinct spoken narrative + pacing/stage cues)
        notes_text = str(s.get("speaker_notes") or "").strip()
        if notes_text:
            stage = s.get("narrative_stage")
            alloc = s.get("allocated_minutes")
            prefix = f"[Stage: {stage} | Pacing: {alloc} min]\n" if (stage and alloc is not None) else ""
            notes_slide = slide.notes_slide
            notes_slide.notes_text_frame.text = f"{prefix}{notes_text}"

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
        return {
            "render_status": "renderer_unavailable",
            "pdf_preview_path": None,
            "png_previews": [],
            "reason": "soffice/libreoffice binary not installed in runtime environment.",
        }

    preview_dir.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(preview_dir), str(pptx_path)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        pdf_path = preview_dir / f"{pptx_path.stem}.pdf"
        if proc.returncode != 0 or not pdf_path.exists():
            return {
                "render_status": "render_failed",
                "pdf_preview_path": None,
                "png_previews": [],
                "reason": proc.stderr or proc.stdout or f"soffice exit {proc.returncode}",
            }
        pngs: list[str] = []
        if pdftoppm:
            p2 = subprocess.run(
                [pdftoppm, "-png", "-r", "150", str(pdf_path), str(preview_dir / "slide")],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if p2.returncode == 0:
                pngs = [str(x) for x in sorted(preview_dir.glob("slide-*.png"))]
        return {
            "render_status": "rendered",
            "pdf_preview_path": str(pdf_path),
            "png_previews": pngs,
            "reason": "Rendered via soffice + pdftoppm.",
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "render_status": "render_failed",
            "pdf_preview_path": None,
            "png_previews": [],
            "reason": str(exc),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build editable PPTX from slide_plan.json and render real previews.")
    parser.add_argument("--brief", default="")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--template-pptx", default="")
    parser.add_argument("--out-pptx", required=True)
    parser.add_argument("--preview-dir", required=True)
    parser.add_argument("--render-report", default="")
    args = parser.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    input_dir = Path(args.input_dir)
    tpl: Path | None = Path(args.template_pptx) if args.template_pptx else None
    if tpl is None and args.brief and Path(args.brief).exists():
        brief = json.loads(Path(args.brief).read_text(encoding="utf-8"))
        tp = brief.get("constraints", {}).get("template_path")
        if tp:
            cand_tpl = Path(tp)
            tpl = cand_tpl if cand_tpl.is_absolute() else (input_dir / cand_tpl)

    deck_info = build_deck(plan, tpl, input_dir, Path(args.out_pptx))
    render_info = render_previews(Path(args.out_pptx), Path(args.preview_dir))
    report = {**deck_info, **render_info}
    if args.render_report:
        rp = Path(args.render_report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
