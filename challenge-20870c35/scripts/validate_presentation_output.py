#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-20870c35
(Academic Presentation Content Organization).

Checks case_id, output_contract compliance, OOXML PPTX validity, slide-count
adherence, single-claim & evidence-strength completeness, non-duplicate speaker notes,
template layout compliance, Q&A prep, preview rendering honesty, verbatim source
grounding, and placeholder bans.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_STRENGTH = {"strong", "moderate", "preliminary", "limitation", "framing"}
ALLOWED_RENDER_STATUS = {"rendered", "renderer_unavailable", "render_failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def token_jaccard(a: str, b: str) -> float:
    sa = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", (a or "").lower()))
    sb = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", (b or "").lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def collect_corpus_norm(input_dir: Path | None, brief_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if brief_data:
        chunks.append(json.dumps(brief_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def inspect_pptx_zip(pptx_path: Path) -> tuple[bool, int, str]:
    if not pptx_path.exists() or pptx_path.stat().st_size == 0:
        return False, 0, f"Missing or empty PPTX: {pptx_path}"
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = zf.namelist()
            if "ppt/presentation.xml" not in names:
                return False, 0, "Invalid PPTX OOXML: missing ppt/presentation.xml"
            slides = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
            return True, len(slides), ""
    except zipfile.BadZipFile:
        return False, 0, f"Corrupt PPTX ZIP file: {pptx_path}"


def validate(
    case_json_path: Path,
    brief_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}

    case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
    expected_case_id = case_data.get("case_id", "")
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    # 1. case_id & output_contract
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 2. Top-level fields, status, placeholder ban
    for req in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req not in res:
            errors.append(f"Missing top-level field '{req}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty string")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    brief_data = json.loads(brief_json_path.read_text(encoding="utf-8")) if (brief_json_path and brief_json_path.exists()) else None

    # 3. Editable PPTX OOXML integrity & slide count check
    ra = body.get("render_artifacts", {})
    pptx_rel = str(ra.get("pptx_path") or "presentation.pptx")
    pptx_path = Path(pptx_rel) if Path(pptx_rel).is_absolute() else (out_dir / pptx_rel)
    if not pptx_path.exists() and (out_dir / Path(pptx_rel).name).exists():
        pptx_path = out_dir / Path(pptx_rel).name

    ok_zip, pptx_slides_n, zip_err = inspect_pptx_zip(pptx_path)
    if not ok_zip:
        errors.append(zip_err)

    slides = body.get("slides", [])
    if not isinstance(slides, list) or len(slides) == 0:
        errors.append("result.slides must be a non-empty list")
        slides = []
    elif ok_zip and len(slides) != pptx_slides_n:
        errors.append(f"result.slides count ({len(slides)}) != actual PPTX slide count ({pptx_slides_n})")

    # 4. Target slide-count constraint adherence
    target_sc = case_data.get("slide_count")
    min_sc = case_data.get("min_slides")
    max_sc = case_data.get("max_slides")
    if isinstance(target_sc, int) and len(slides) != target_sc:
        errors.append(f"Slide count ({len(slides)}) violates exact case.json slide_count ({target_sc})")
    if isinstance(min_sc, int) and len(slides) < min_sc:
        errors.append(f"Slide count ({len(slides)}) < min_slides ({min_sc})")
    if isinstance(max_sc, int) and len(slides) > max_sc:
        errors.append(f"Slide count ({len(slides)}) > max_slides ({max_sc})")

    # 5. Template layout validation (when template layouts were discovered)
    allowed_layouts: set[str] = set()
    if brief_data and brief_data.get("pptx_templates_or_decks"):
        for td in brief_data["pptx_templates_or_decks"]:
            for lay in td.get("slide_layouts", []):
                if lay.get("name"):
                    allowed_layouts.add(str(lay["name"]).strip().lower())

    # 6. Per-slide claims, notes non-duplication, and source mappings
    for idx, sl in enumerate(slides):
        if not isinstance(sl, dict):
            errors.append(f"slides[{idx}] must be an object")
            continue
        for req in ("slide_number", "layout_name", "title", "key_claim", "evidence_strength", "speaker_notes", "source_mappings"):
            if req not in sl or (isinstance(sl[req], str) and not sl[req].strip()):
                errors.append(f"slides[{idx}] missing non-empty '{req}'")
        if sl.get("evidence_strength") not in ALLOWED_STRENGTH:
            errors.append(f"slides[{idx}] invalid evidence_strength {sl.get('evidence_strength')!r}")
        if allowed_layouts and str(sl.get("layout_name", "")).strip().lower() not in allowed_layouts:
            errors.append(f"slides[{idx}] layout_name {sl.get('layout_name')!r} not in template layouts {sorted(allowed_layouts)}")

        bullets = " ".join(str(b) for b in sl.get("on_slide_bullets", []))
        notes = str(sl.get("speaker_notes", ""))
        if not notes.strip():
            errors.append(f"slides[{idx}] speaker_notes cannot be empty")
        elif bullets.strip() and (norm_cmp(notes) == norm_cmp(bullets) or token_jaccard(notes, bullets) > 0.72):
            errors.append(f"slides[{idx}] speaker_notes duplicates on_slide_bullets instead of providing spoken narrative")

        smaps = sl.get("source_mappings", [])
        if not isinstance(smaps, list) or len(smaps) == 0:
            errors.append(f"slides[{idx}] source_mappings must be non-empty")

    # 7. Q&A prep completeness
    qa = body.get("qa_prep", [])
    if not isinstance(qa, list) or len(qa) == 0:
        errors.append("result.qa_prep must contain at least one anticipated Q&A entry")

    # 8. Preview rendering honesty
    rstat = ra.get("render_status")
    unc = res.get("uncertainties", [])
    if rstat not in ALLOWED_RENDER_STATUS:
        errors.append(f"render_artifacts.render_status invalid: {rstat!r}")
    elif rstat == "rendered":
        pdf_p = ra.get("pdf_preview_path")
        pngs = ra.get("png_previews", [])
        if not pdf_p or not Path(pdf_p).exists() or Path(pdf_p).stat().st_size == 0:
            errors.append("render_status='rendered' but pdf_preview_path is missing or empty")
        if not isinstance(pngs, list) or not all(Path(p).exists() and Path(p).stat().st_size > 0 for p in pngs):
            errors.append("render_status='rendered' but one or more png_previews do not exist")
    elif rstat in ("renderer_unavailable", "render_failed"):
        if not any(isinstance(u, dict) and "render" in str(u.get("issue_type", "")).lower() for u in (unc if isinstance(unc, list) else [])):
            errors.append("render_status is unavailable/failed but uncertainties lacks renderer notice")

    # 9 & 10. Evidence verbatim grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_norm(input_dir or case_json_path.parent, brief_data)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{idx}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{idx}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/brief corpus")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate academic presentation deliverables and result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--brief-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.brief_json) if args.brief_json else None,
        Path(args.out_dir),
        Path(args.input_dir) if args.input_dir else None,
    )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
