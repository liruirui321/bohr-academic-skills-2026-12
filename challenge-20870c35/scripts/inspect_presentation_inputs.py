#!/usr/bin/env python3
"""
Academic presentation input & template inspector for challenge-20870c35.
Inspects /input (case.json, task.md, master/layout PPTX template or starting deck,
source PDFs/Markdown/JSONs/images, and available render binaries) using stdlib
with optional python-pptx enhancement.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

try:
    from pptx import Presentation  # type: ignore
except ImportError:
    Presentation = None


FIG_REF_RE = re.compile(r"\b(?:Fig(?:ure)?\.?\s*\d+[A-Za-z]?|Table\s*\d+[A-Za-z]?|Eq\.?\s*\(?\d+\)?)\b", re.I)


def probe_tools() -> dict[str, str | None]:
    return {
        cmd: shutil.which(cmd)
        for cmd in ("soffice", "libreoffice", "pdftoppm", "pdftotext", "pdfinfo", "fc-list")
    }


def inspect_pptx(pptx_path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "filename": pptx_path.name,
        "path": str(pptx_path),
        "slide_layouts": [],
        "existing_slides": [],
        "slide_count": 0,
        "width_in": None,
        "height_in": None,
    }
    if Presentation is not None:
        prs = Presentation(str(pptx_path))
        info["width_in"] = round(prs.slide_width / 914400, 2)
        info["height_in"] = round(prs.slide_height / 914400, 2)
        for idx, lay in enumerate(prs.slide_layouts):
            phs = [{"idx": ph.placeholder_format.idx, "name": ph.name, "type": str(ph.placeholder_format.type)} for ph in lay.placeholders]
            info["slide_layouts"].append({"index": idx, "name": lay.name, "placeholders": phs})
        for s_idx, slide in enumerate(prs.slides, start=1):
            texts = [sh.text.strip() for sh in slide.shapes if getattr(sh, "has_text_frame", False) and sh.text.strip()]
            notes = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
            info["existing_slides"].append({
                "slide_number": s_idx,
                "layout_name": slide.slide_layout.name,
                "text_preview": " | ".join(texts)[:300],
                "has_notes": bool(notes),
            })
        info["slide_count"] = len(prs.slides)
        return info

    # Stdlib OOXML fallback
    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = zf.namelist()
        slide_xmls = sorted(n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n))
        layout_xmls = sorted(n for n in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n))
        info["slide_count"] = len(slide_xmls)
        for idx, lname in enumerate(layout_xmls):
            root = ET.fromstring(zf.read(lname))
            c_sld = root.find("{http://schemas.openxmlformats.org/presentationml/2006/main}cSld")
            name = c_sld.attrib.get("name", f"Layout-{idx}") if c_sld is not None else f"Layout-{idx}"
            info["slide_layouts"].append({"index": idx, "name": name, "placeholders": []})
    return info


def image_dimensions(img_path: Path) -> tuple[int | None, int | None]:
    data = img_path.read_bytes()[:64]
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    return None, None


def extract_pdf_text(pdf_path: Path) -> dict[str, Any]:
    pdftotext = shutil.which("pdftotext")
    pages: list[dict[str, Any]] = []
    method = "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=45, check=False)
            if proc.returncode == 0:
                method = "pdftotext"
                raw_pages = proc.stdout.split("\f")
                if len(raw_pages) > 1 and not raw_pages[-1].strip():
                    raw_pages = raw_pages[:-1]
                for idx, txt in enumerate(raw_pages, start=1):
                    refs = sorted(set(FIG_REF_RE.findall(txt)))
                    pages.append({"page": idx, "char_count": len(txt.strip()), "refs_found": refs, "text": txt.strip()[:2500]})
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {"source_document_id": pdf_path.name, "extraction_method": method, "page_count": len(pages), "pages": pages}


def inspect_inputs(input_dir: Path) -> dict[str, Any]:
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_data = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    tools = probe_tools()
    pptx_files: list[dict[str, Any]] = []
    source_docs: list[dict[str, Any]] = []
    image_assets: list[dict[str, Any]] = []
    files_inventory: list[dict[str, Any]] = []
    uncertainties: list[dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".pptx":
            pptx_files.append(inspect_pptx(p))
        elif ext == ".pdf":
            source_docs.append(extract_pdf_text(p))
        elif ext in (".md", ".txt", ".json"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            source_docs.append({
                "source_document_id": rel,
                "extraction_method": "utf8_text",
                "page_count": 1,
                "pages": [{"page": 1, "char_count": len(txt), "refs_found": sorted(set(FIG_REF_RE.findall(txt))), "text": txt[:3000]}],
            })
        elif ext in (".png", ".jpg", ".jpeg"):
            w, h = image_dimensions(p)
            low_res = (w is not None and w < 300) or (h is not None and h < 300)
            image_assets.append({"path": rel, "bytes": p.stat().st_size, "width_px": w, "height_px": h, "low_resolution_warning": low_res})
            if low_res:
                uncertainties.append({
                    "issue_type": "low_resolution_figure",
                    "description": f"Image {rel} has dimensions {w}x{h}px (<300px threshold).",
                    "manual_review_target": rel,
                })

    if not (tools.get("soffice") or tools.get("libreoffice")):
        uncertainties.append({
            "issue_type": "renderer_unavailable",
            "description": "LibreOffice (soffice) not installed in current environment; real PDF/PNG preview rendering unavailable.",
            "manual_review_target": "environment:office-renderer",
        })

    constraints = {
        "audience": case_data.get("audience") or case_data.get("target_audience") or "academic_review_committee",
        "goal": case_data.get("presentation_goal") or case_data.get("goal") or "Communicate core research claims clearly with traceable evidence.",
        "duration_minutes": case_data.get("duration_minutes") or case_data.get("time_budget_minutes") or 10,
        "slide_count": case_data.get("slide_count"),
        "min_slides": case_data.get("min_slides"),
        "max_slides": case_data.get("max_slides"),
        "template_path": case_data.get("template_path") or (pptx_files[0]["path"] if pptx_files else None),
    }

    return {
        "case_id": str(case_data.get("case_id", "")),
        "output_contract": case_data.get("output_contract", {}),
        "constraints": constraints,
        "task_excerpt": task_text[:1000],
        "tools_probed": tools,
        "python_pptx_available": Presentation is not None,
        "files_inventory": files_inventory,
        "pptx_templates_or_decks": pptx_files,
        "source_documents": source_docs,
        "image_assets": image_assets,
        "uncertainties": uncertainties,
    }


def render_markdown(brief: dict[str, Any]) -> str:
    c = brief["constraints"]
    lines = [
        f"# Presentation Brief (`{brief['case_id']}`)",
        "",
        f"- Audience: **{c['audience']}** | Duration: **{c['duration_minutes']} min** | Target slide count: **{c['slide_count']}**",
        f"- Goal: {c['goal']}",
        f"- Template/Starting PPTX: `{c['template_path']}` | `python-pptx` available: `{brief['python_pptx_available']}`",
        "",
        "## Available Master Layouts",
    ]
    for p in brief["pptx_templates_or_decks"]:
        lines.append(f"### `{p['filename']}` ({p['slide_count']} existing slides)")
        for lay in p["slide_layouts"]:
            lines.append(f"- [{lay['index']}] `{lay['name']}`")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect academic presentation inputs, constraints, and PPTX templates.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    brief = inspect_inputs(Path(args.input_dir))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(brief), encoding="utf-8")
    print(json.dumps({"case_id": brief["case_id"], "templates": len(brief["pptx_templates_or_decks"]), "sources": len(brief["source_documents"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
