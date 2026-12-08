#!/usr/bin/env python3
"""Academic presentation input & template inspector for challenge-20870c35."""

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

from deck_common import FIG_REF_RE, METRIC_RE, discover_input_dir, write_json

try:
    from pptx import Presentation  # type: ignore
except ImportError:
    Presentation = None

APPENDIX_RE = re.compile(
    r"\b(?:appendix|supplementary|sensitivity\s+analysis|extended\s+(?:data|table|results)|table\s*s\d+|fig(?:ure)?\.?\s*s\d+)\b",
    re.I,
)
AUDIENCE_PACING: dict[str, tuple[float, float]] = {
    "specialist_conference": (1.0, 1.5),
    "interdisciplinary": (1.2, 2.0),
    "thesis_defense": (1.2, 2.0),
    "lab_group_meeting": (1.0, 1.8),
}


def normalize_audience_level(raw: str) -> str:
    s = (raw or "").strip().lower()
    for keys, level in (
        (("interdisciplin", "broad", "general", "cross"), "interdisciplinary"),
        (("thesis", "defense", "committee", "grant", "panel", "review"), "thesis_defense"),
        (("lab", "group", "weekly", "progress"), "lab_group_meeting"),
    ):
        if any(k in s for k in keys):
            return level
    return "specialist_conference"


def probe_tools() -> dict[str, str | None]:
    return {cmd: shutil.which(cmd) for cmd in ("soffice", "libreoffice", "pdftoppm", "pdftotext", "pdfinfo", "fc-list")}


def inspect_pptx(pptx_path: Path, uncertainties: list[dict[str, Any]]) -> dict[str, Any]:
    info: dict[str, Any] = {"filename": pptx_path.name, "path": str(pptx_path), "slide_layouts": [], "existing_slides": [], "slide_count": 0, "width_in": None, "height_in": None}
    try:
        if Presentation is not None:
            prs = Presentation(str(pptx_path))
            info["width_in"], info["height_in"] = round(prs.slide_width / 914400, 2), round(prs.slide_height / 914400, 2)
            for idx, lay in enumerate(prs.slide_layouts):
                phs = [{"idx": ph.placeholder_format.idx, "name": ph.name, "type": str(ph.placeholder_format.type)} for ph in lay.placeholders]
                info["slide_layouts"].append({"index": idx, "name": lay.name, "placeholders": phs})
            for s_idx, slide in enumerate(prs.slides, start=1):
                texts = [sh.text.strip() for sh in slide.shapes if getattr(sh, "has_text_frame", False) and sh.text.strip()]
                notes = slide.notes_slide.notes_text_frame.text.strip() if (slide.has_notes_slide and slide.notes_slide.notes_text_frame) else ""
                info["existing_slides"].append({"slide_number": s_idx, "layout_name": slide.slide_layout.name, "text_preview": " | ".join(texts)[:300], "has_notes": bool(notes)})
            info["slide_count"] = len(prs.slides)
            return info
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = zf.namelist()
            info["slide_count"] = sum(1 for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n))
            for idx, lname in enumerate(sorted(n for n in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n))):
                c_sld = ET.fromstring(zf.read(lname)).find("{http://schemas.openxmlformats.org/presentationml/2006/main}cSld")
                info["slide_layouts"].append({"index": idx, "name": c_sld.attrib.get("name", f"Layout-{idx}") if c_sld is not None else f"Layout-{idx}", "placeholders": []})
    except Exception as exc:
        uncertainties.append({"issue_type": "corrupt_template_pptx", "description": f"Failed to parse PPTX template {pptx_path.name}: {exc}", "manual_review_target": pptx_path.name})
    return info


def image_dimensions(img_path: Path) -> tuple[int | None, int | None]:
    raw = img_path.read_bytes()
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 24:
        w, h = struct.unpack(">II", raw[16:24])
        return int(w), int(h)
    if raw.startswith(b"\xff\xd8"):
        pos, n = 2, len(raw)
        sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
        while pos < n:
            while pos < n and raw[pos] == 0xFF:
                pos += 1
            if pos >= n:
                break
            marker = raw[pos]
            pos += 1
            if marker in (0xD8, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if marker in (0xD9, 0xDA) or pos + 2 > n:
                break
            seg_len = struct.unpack(">H", raw[pos:pos + 2])[0]
            if seg_len < 2 or pos + seg_len > n:
                break
            if marker in sof and pos + 7 <= n:
                h, w = struct.unpack(">HH", raw[pos + 3:pos + 7])
                return int(w), int(h)
            pos += seg_len
    return None, None


def extract_pdf_text(pdf_path: Path, uncertainties: list[dict[str, Any]]) -> dict[str, Any]:
    pdftotext, pages, method = shutil.which("pdftotext"), [], "none"
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(pdf_path), "-"], capture_output=True, text=True, timeout=45, check=False)
            if proc.returncode == 0:
                method = "pdftotext"
                raw_pages = proc.stdout.split("\f")
                if len(raw_pages) > 1 and not raw_pages[-1].strip():
                    raw_pages = raw_pages[:-1]
                pages = [{"page": idx, "char_count": len(t.strip()), "refs_found": sorted(set(FIG_REF_RE.findall(t))), "text": t.strip()[:12000]} for idx, t in enumerate(raw_pages, start=1)]
        except (OSError, subprocess.TimeoutExpired):
            pass
    if not pages or sum(p.get("char_count", 0) for p in pages) == 0:
        uncertainties.append({"issue_type": "unreadable_pdf_text", "description": f"PDF {pdf_path.name} yielded no extractable text layer.", "manual_review_target": pdf_path.name})
    return {"source_document_id": pdf_path.name, "extraction_method": method, "page_count": len(pages), "pages": pages}


def inspect_inputs(input_dir: Path) -> dict[str, Any]:
    case_path, task_path = input_dir / "case.json", input_dir / "task.md"
    case_data: dict[str, Any] = {}
    uncertainties: list[dict[str, Any]] = []
    if case_path.exists():
        try:
            loaded = json.loads(case_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                uncertainties.append({"issue_type": "malformed_case_json", "description": "case.json root is not an object.", "manual_review_target": "case.json"})
        except json.JSONDecodeError as exc:
            uncertainties.append({"issue_type": "malformed_case_json", "description": f"Invalid case.json: {exc}", "manual_review_target": "case.json"})
    task_text = task_path.read_text(encoding="utf-8", errors="replace") if task_path.exists() else ""

    tools = probe_tools()
    pptx_files, source_docs, image_assets, files_inventory = [], [], [], []
    for exp_key in ("expected_figures", "required_materials", "materials"):
        for rel in (case_data.get(exp_key) if isinstance(case_data.get(exp_key), list) else []):
            if isinstance(rel, str) and rel.strip() and not (input_dir / rel).exists():
                uncertainties.append({"issue_type": "missing_expected_material", "description": f"Expected input file '{rel}' listed in case.json is missing.", "manual_review_target": rel})

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(input_dir).as_posix()
        files_inventory.append({"path": rel, "bytes": p.stat().st_size})
        if rel in ("case.json", "task.md"):
            continue
        ext = p.suffix.lower()
        if ext == ".pptx":
            pptx_files.append(inspect_pptx(p, uncertainties))
        elif ext == ".pdf":
            source_docs.append(extract_pdf_text(p, uncertainties))
        elif ext in (".md", ".txt", ".json", ".csv", ".tsv"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            source_docs.append({"source_document_id": rel, "extraction_method": "utf8_text", "page_count": 1, "pages": [{"page": 1, "char_count": len(txt.strip()), "refs_found": sorted(set(FIG_REF_RE.findall(txt))), "text": txt[:20000]}]})
        elif ext in (".png", ".jpg", ".jpeg"):
            w, h = image_dimensions(p)
            low_res = (w is not None and w < 300) or (h is not None and h < 300)
            image_assets.append({"path": rel, "bytes": p.stat().st_size, "width_px": w, "height_px": h, "low_resolution_warning": low_res})
            if low_res:
                uncertainties.append({"issue_type": "low_resolution_figure", "description": f"Image {rel} has dimensions {w}x{h}px (<300px threshold).", "manual_review_target": rel})

    env_notes = [] if (tools.get("soffice") or tools.get("libreoffice")) else ["LibreOffice (soffice) unavailable; real PDF/PNG preview rendering will report renderer_unavailable."]
    aud_level = normalize_audience_level(str(case_data.get("audience_level") or case_data.get("audience") or case_data.get("target_audience") or "thesis_defense"))
    talk_dur = float(case_data.get("talk_duration_minutes") or case_data.get("duration_minutes") or case_data.get("time_budget_minutes") or 10)

    all_doc_text = "\n".join(pg.get("text", "") for doc in source_docs for pg in doc.get("pages", []))
    source_metrics = list(dict.fromkeys(m.group(0).strip() for m in METRIC_RE.finditer(all_doc_text)))
    all_refs = list(dict.fromkeys(r for doc in source_docs for pg in doc.get("pages", []) for r in pg.get("refs_found", [])))
    appendix_cues = sorted(set(APPENDIX_RE.findall(all_doc_text)))
    min_mps, max_mps = AUDIENCE_PACING[aud_level]
    rec_min = max(1, int(talk_dur // max_mps))
    rec_max = max(rec_min, int(talk_dur // min_mps))

    readable_chars = sum(pg.get("char_count", 0) for doc in source_docs for pg in doc.get("pages", []))
    if not source_docs or readable_chars == 0:
        status, status_reason = "cannot_determine", "No readable source paper or material found in input directory."
    elif uncertainties:
        status, status_reason = "partial", "; ".join(u["description"] for u in uncertainties[:3])
    else:
        status, status_reason = "success", "Inspected audience level, time budget, master template, and grounded source materials cleanly."

    return {
        "case_id": str(case_data.get("case_id", "")),
        "input_dir": str(input_dir),
        "status": status,
        "status_reason": status_reason,
        "output_contract": case_data.get("output_contract", {}),
        "constraints": {
            "audience": case_data.get("audience") or case_data.get("target_audience") or aud_level,
            "audience_level": aud_level,
            "goal": case_data.get("presentation_goal") or case_data.get("goal") or "Communicate core research claims clearly with traceable evidence.",
            "duration_minutes": talk_dur,
            "talk_duration_minutes": talk_dur,
            "slide_count": case_data.get("slide_count"),
            "min_slides": case_data.get("min_slides"),
            "max_slides": case_data.get("max_slides"),
            "template_path": case_data.get("template_path") or (pptx_files[0]["path"] if pptx_files else None),
        },
        "pacing_budget": {
            "audience_level": aud_level,
            "talk_duration_minutes": talk_dur,
            "target_minutes_per_slide": [min_mps, max_mps],
            "recommended_core_slides": [rec_min, rec_max],
            "appendix_or_sensitivity_cues": appendix_cues,
            "backup_triage_recommended": bool(appendix_cues) or (len(all_refs) > rec_max),
        },
        "task_excerpt": task_text[:1000],
        "tools_probed": tools,
        "environment_notes": env_notes,
        "python_pptx_available": Presentation is not None,
        "files_inventory": files_inventory,
        "pptx_templates_or_decks": pptx_files,
        "source_documents": source_docs,
        "source_refs_found": all_refs,
        "source_metrics": source_metrics,
        "image_assets": image_assets,
        "uncertainties": uncertainties,
    }


def render_markdown(brief: dict[str, Any]) -> str:
    c, pb = brief["constraints"], brief["pacing_budget"]
    lines = [
        f"# Presentation Brief (`{brief['case_id']}`)", "",
        f"- Status: **{brief['status']}** | Audience: **{c['audience_level']}** | Duration: **{c['talk_duration_minutes']} min** | Target slides: **{c['slide_count']}**",
        f"- Recommended core slides: **{pb['recommended_core_slides']}** ({pb['target_minutes_per_slide']} min/slide) | Backup triage: **{pb['backup_triage_recommended']}**",
        f"- Goal: {c['goal']}",
        f"- Template/Deck: `{c['template_path']}` | `python-pptx`: `{brief['python_pptx_available']}`", "",
        "## Available Master Layouts",
    ]
    for p in brief["pptx_templates_or_decks"]:
        lines.append(f"### `{p['filename']}` ({p['slide_count']} existing slides)")
        lines.extend(f"- [{lay['index']}] `{lay['name']}`" for lay in p["slide_layouts"])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect academic presentation inputs, constraints, and PPTX templates.")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="/app/work/presentation_brief.json")
    parser.add_argument("--md-out", default="")
    args = parser.parse_args()

    brief = inspect_inputs(discover_input_dir(args.input_dir))
    write_json(Path(args.out), brief)
    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown(brief), encoding="utf-8")
    print(json.dumps({"case_id": brief["case_id"], "status": brief["status"], "templates": len(brief["pptx_templates_or_decks"]), "sources": len(brief["source_documents"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
