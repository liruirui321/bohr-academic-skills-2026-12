#!/usr/bin/env python3
"""
V2 deterministic output & provenance validator for challenge-20870c35
(Academic Presentation Content Organization).

Checks:
  1. case_id & output_contract compliance
  2. Top-level status, status_reason, uncertainties & placeholder ban
  3. OOXML PPTX integrity & slide count match
  4. Target slide-count adherence
  5. Audience level, live time-budget conservation (sum <= duration), zero overstuffed slides
  6. 1-core-claim-per-slide uniqueness, narrative arc stage, non-duplicate speaker notes
  7. Verbatim metric/figure/table grounding (evidence_refs / source_mappings), no ungrounded hype
  8. Visual vs backup-slide triage coherence & Q&A linkage
  9. Master template layout compliance & honest preview render status
 10. Top-level evidence[] verbatim grounding
"""

from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_STRENGTH = {"strong", "moderate", "preliminary", "limitation", "framing"}
ALLOWED_STAGES = {"hook_gap", "method_design", "quantitative_evidence", "ablation_limitation", "takeaway", "backup_qa"}
ALLOWED_ROLES = {"core_visual", "core_text", "backup_qa"}
ALLOWED_RENDER_STATUS = {"rendered", "renderer_unavailable", "render_failed"}
ALLOWED_AUDIENCE_LEVELS = {"specialist_conference", "interdisciplinary", "thesis_defense", "lab_group_meeting"}

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
GENERIC_CLAIM_RE = re.compile(r"^(?:introduction|background|methods?|methodology|results?|discussion|conclusion|summary|overview|references?|q&a)\.?$", re.I)
HYPE_RE = re.compile(
    r"\b(?:revolutioniz(?:e|es|ing)|completely\s+solves?|dramatically\s+outperforms?\s+all|"
    r"groundbreaking\s+breakthrough|unprecedented\s+perfection|universally\s+superior)\b",
    re.I,
)
METRIC_TOKEN_RE = re.compile(
    r"(?:\b(?:HR|OR|RR|R²|R2|F1|AUC|P|p)\s*[=<>≤≥]\s*-?\d+(?:\.\d+)?%?|"
    r"(?<![a-zA-Z0-9.])[+-]?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|°C|\b(?:ms|μs|s|min|h|hours|days|K|nm|μm|mm|cm|mL|mg|kg|au|nodes|samples|cases|patients|x)\b|g/L\b|m/s\b))",
    re.I,
)
FIG_TABLE_RE = re.compile(r"\b(Fig(?:ure)?\.?\s*S?\d+[A-Za-z]?|Table\s*S?\d+[A-Za-z]?)\b", re.I)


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
        for doc in brief_data.get("source_documents", []) or []:
            if isinstance(doc, dict):
                for pg in doc.get("pages", []) or []:
                    if isinstance(pg, dict) and pg.get("text"):
                        chunks.append(str(pg["text"]))
        if brief_data.get("task_excerpt"):
            chunks.append(str(brief_data["task_excerpt"]))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def collect_source_metric_tokens(input_dir: Path | None, brief_data: dict[str, Any] | None) -> set[str]:
    """Collect exact numeric tokens strictly from research/source materials (excluding case/brief duration metadata)."""
    chunks: list[str] = []
    if brief_data:
        for doc in brief_data.get("source_documents", []) or []:
            if isinstance(doc, dict):
                for pg in doc.get("pages", []) or []:
                    if isinstance(pg, dict) and pg.get("text"):
                        chunks.append(str(pg["text"]))
        for m in brief_data.get("source_metrics", []) or []:
            chunks.append(str(m))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            if p.name.lower() in ("case.json", "task.md", "presentation_brief.json", "slide_plan.json"):
                continue
            if p.suffix.lower() in (".json", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    joined = re.sub(r"(?<=\d),(?=\d{3}\b)", "", " ".join(chunks))
    return set(re.findall(r"-?\d+(?:\.\d+)?", joined))


def _resolve_out_file(raw_path: str, out_dir: Path) -> Path:
    p = Path(raw_path)
    if p.is_absolute():
        return p
    cand = out_dir / p
    if cand.exists():
        return cand
    alt = out_dir / p.name
    return alt if alt.exists() else cand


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


def _extract_num_cores(token: str) -> list[str]:
    return [m.replace(",", "") for m in re.findall(r"-?\d+(?:,\d{3})*(?:\.\d+)?", token)]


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
    corpus_norm = collect_corpus_norm(input_dir or case_json_path.parent, brief_data)
    source_num_tokens = collect_source_metric_tokens(input_dir or case_json_path.parent, brief_data)

    # 3. Editable PPTX OOXML integrity & slide count check
    ra = body.get("render_artifacts", {})
    pptx_rel = str(ra.get("pptx_path") or "presentation.pptx")
    pptx_path = Path(pptx_rel) if Path(pptx_rel).is_absolute() else (out_dir / pptx_rel)
    if not pptx_path.exists() and (out_dir / Path(pptx_rel).name).exists():
        pptx_path = out_dir / Path(pptx_rel).name

    slides = body.get("slides", [])
    if status == "cannot_determine" and isinstance(slides, list) and len(slides) == 0:
        if not res.get("uncertainties"):
            errors.append("status='cannot_determine' with empty slides requires non-empty uncertainties[]")
        return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}

    ok_zip, pptx_slides_n, zip_err = inspect_pptx_zip(pptx_path)
    if not ok_zip:
        errors.append(zip_err)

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

    # 5. Audience level & live time-budget check
    pbs = body.get("presentation_brief_summary", {})
    if not isinstance(pbs, dict):
        errors.append("result.presentation_brief_summary must be an object")
        pbs = {}
    aud_lvl = pbs.get("audience_level")
    if aud_lvl is not None and aud_lvl not in ALLOWED_AUDIENCE_LEVELS:
        errors.append(f"Invalid audience_level {aud_lvl!r}")
    talk_budget = float(
        case_data.get("talk_duration_minutes")
        or case_data.get("duration_minutes")
        or pbs.get("talk_duration_minutes")
        or pbs.get("duration_minutes")
        or 0
    )

    # 6. Template layout discovery
    allowed_layouts: set[str] = set()
    if brief_data and brief_data.get("pptx_templates_or_decks"):
        for td in brief_data["pptx_templates_or_decks"]:
            for lay in td.get("slide_layouts", []):
                if lay.get("name"):
                    allowed_layouts.add(str(lay["name"]).strip().lower())

    # 7. Per-slide claims, time budget, non-overstuffed bullets, notes, metrics, hype & triage
    seen_claims: dict[str, int] = {}
    live_minutes_total = 0.0
    backup_slide_nums: set[int] = set()

    for idx, sl in enumerate(slides):
        if not isinstance(sl, dict):
            errors.append(f"slides[{idx}] must be an object")
            continue
        for req in ("slide_number", "layout_name", "title", "key_claim", "evidence_strength", "speaker_notes"):
            if req not in sl or (isinstance(sl[req], str) and not sl[req].strip()):
                errors.append(f"slides[{idx}] missing non-empty '{req}'")
        if sl.get("evidence_strength") not in ALLOWED_STRENGTH:
            errors.append(f"slides[{idx}] invalid evidence_strength {sl.get('evidence_strength')!r}")
        if allowed_layouts and str(sl.get("layout_name", "")).strip().lower() not in allowed_layouts:
            errors.append(f"slides[{idx}] layout_name {sl.get('layout_name')!r} not in template layouts {sorted(allowed_layouts)}")

        # Narrative stage & role/backup triage
        nstage = sl.get("narrative_stage")
        if nstage not in ALLOWED_STAGES:
            errors.append(f"slides[{idx}] invalid or missing narrative_stage {nstage!r}")
        srole = sl.get("slide_role")
        if srole not in ALLOWED_ROLES:
            errors.append(f"slides[{idx}] invalid or missing slide_role {srole!r}")
        is_bk = sl.get("is_backup")
        if not isinstance(is_bk, bool):
            errors.append(f"slides[{idx}] missing boolean 'is_backup'")
            is_bk = (srole == "backup_qa" or nstage == "backup_qa")
        if is_bk and (srole != "backup_qa" or nstage != "backup_qa"):
            errors.append(f"slides[{idx}] is_backup=true must have slide_role='backup_qa' and narrative_stage='backup_qa'")
        if not is_bk and (srole == "backup_qa" or nstage == "backup_qa"):
            errors.append(f"slides[{idx}] backup_qa role/stage requires is_backup=true")

        # Per-slide time allocation
        alloc = sl.get("allocated_minutes")
        if not isinstance(alloc, (int, float)) or alloc < 0:
            errors.append(f"slides[{idx}] missing valid non-negative numeric 'allocated_minutes'")
        else:
            if is_bk:
                backup_slide_nums.add(int(sl.get("slide_number") or (idx + 1)))
                if alloc > 0:
                    errors.append(f"slides[{idx}] backup slide must have allocated_minutes == 0 (excluded from live budget)")
            else:
                if alloc <= 0:
                    errors.append(f"slides[{idx}] live core slide must have allocated_minutes > 0")
                live_minutes_total += float(alloc)

        # Unique, non-generic key_claim
        claim = str(sl.get("key_claim") or "").strip()
        if claim:
            if GENERIC_CLAIM_RE.match(claim):
                errors.append(f"slides[{idx}] key_claim {claim!r} is a generic topic label, not an active claim")
            cnorm = norm_cmp(claim)
            if cnorm in seen_claims:
                errors.append(f"slides[{idx}] duplicates key_claim from slide {seen_claims[cnorm]}")
            else:
                seen_claims[cnorm] = int(sl.get("slide_number") or (idx + 1))

        # Anti-overstuffed bullets + non-duplicative speaker notes
        raw_bullets = sl.get("on_slide_bullets", [])
        if not isinstance(raw_bullets, list):
            errors.append(f"slides[{idx}] on_slide_bullets must be an array")
            raw_bullets = []
        if len(raw_bullets) > 5:
            errors.append(f"slides[{idx}] is overstuffed ({len(raw_bullets)} bullets > max 5)")
        for b_i, b_txt in enumerate(raw_bullets):
            if len(str(b_txt)) > 140:
                errors.append(f"slides[{idx}] bullet[{b_i}] is overstuffed ({len(str(b_txt))} chars > 140)")

        bullets = " ".join(str(b) for b in raw_bullets)
        notes = str(sl.get("speaker_notes", ""))
        if not notes.strip():
            errors.append(f"slides[{idx}] speaker_notes cannot be empty")
        elif bullets.strip() and (norm_cmp(notes) == norm_cmp(bullets) or token_jaccard(notes, bullets) > 0.72):
            errors.append(f"slides[{idx}] speaker_notes duplicates on_slide_bullets instead of providing spoken narrative")

        # Source mappings / evidence_refs + verbatim excerpt grounding
        refs = sl.get("evidence_refs") or sl.get("source_mappings") or []
        if not isinstance(refs, list) or len(refs) == 0:
            errors.append(f"slides[{idx}] must include non-empty evidence_refs or source_mappings")
            refs = []
        else:
            for r_i, ref in enumerate(refs):
                if not isinstance(ref, dict):
                    errors.append(f"slides[{idx}] ref[{r_i}] must be an object")
                    continue
                for rk in ("source_document_id", "locator", "verbatim_excerpt"):
                    if not str(ref.get(rk) or "").strip():
                        errors.append(f"slides[{idx}] ref[{r_i}] missing non-empty '{rk}'")
                ex = str(ref.get("verbatim_excerpt") or "")
                if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                    errors.append(f"slides[{idx}] ref[{r_i}] verbatim_excerpt is not grounded in /input corpus")

        # Quantitative metric grounding + figure/table ref binding + hype ban
        slide_surface = f"{claim} {bullets}"
        for hm in HYPE_RE.finditer(slide_surface):
            phrase = hm.group(0)
            if corpus_norm and norm_cmp(phrase) not in corpus_norm:
                errors.append(f"slides[{idx}] contains ungrounded hype phrasing {phrase!r}")

        if source_num_tokens:
            for mm in METRIC_TOKEN_RE.finditer(slide_surface):
                tok = mm.group(0).strip()
                cores = _extract_num_cores(tok)
                if idx == 0 and talk_budget > 0 and re.fullmatch(r"\d+(?:\.\d+)?\s*min", tok, re.I) and cores and abs(float(cores[0]) - talk_budget) < 1e-6:
                    continue
                if cores and not all(c in source_num_tokens for c in cores):
                    errors.append(f"slides[{idx}] contains ungrounded metric claim {tok!r} absent from /input sources")

        refs_joined = " ".join(f"{r.get('locator','')} {r.get('verbatim_excerpt','')}" for r in refs if isinstance(r, dict)).lower()
        ft_refs = [str(x) for x in sl.get("figure_table_refs", []) if str(x).strip()]
        for ft in set(ft_refs + FIG_TABLE_RE.findall(slide_surface)):
            ft_norm = re.sub(r"\s+", " ", ft.strip().lower()).replace("figure", "fig")
            refs_norm = re.sub(r"\s+", " ", refs_joined).replace("figure", "fig")
            ft_short = ft_norm.replace(".", "")
            if ft_short not in refs_norm.replace(".", ""):
                errors.append(f"slides[{idx}] references {ft!r} without matching locator/excerpt in evidence_refs/source_mappings")

    if talk_budget > 0 and live_minutes_total > talk_budget + 1e-6:
        errors.append(f"Live slide time allocation ({round(live_minutes_total, 2)} min) exceeds talk_duration_minutes ({talk_budget} min)")

    # 8. Q&A prep completeness & backup slide linkage
    qa = body.get("qa_prep", [])
    if not isinstance(qa, list) or len(qa) == 0:
        errors.append("result.qa_prep must contain at least one anticipated Q&A entry")
    elif backup_slide_nums:
        qa_targets = {str(item.get("target_slide")) for item in qa if isinstance(item, dict)}
        for bnum in sorted(backup_slide_nums):
            if str(bnum) not in qa_targets:
                warnings.append(f"Backup slide #{bnum} is not cross-referenced by qa_prep[].target_slide")

    # 9. Preview rendering honesty
    rstat = ra.get("render_status")
    unc = res.get("uncertainties", [])
    if rstat not in ALLOWED_RENDER_STATUS:
        errors.append(f"render_artifacts.render_status invalid: {rstat!r}")
    elif rstat == "rendered":
        pdf_p = ra.get("pdf_preview_path")
        pngs = ra.get("png_previews", [])
        pdf_resolved = _resolve_out_file(str(pdf_p), out_dir) if pdf_p else None
        if not pdf_resolved or not pdf_resolved.exists() or pdf_resolved.stat().st_size == 0:
            errors.append("render_status='rendered' but pdf_preview_path is missing or empty")
        if not isinstance(pngs, list) or not all(_resolve_out_file(str(p), out_dir).exists() and _resolve_out_file(str(p), out_dir).stat().st_size > 0 for p in pngs):
            errors.append("render_status='rendered' but one or more png_previews do not exist")
    elif rstat == "renderer_unavailable":
        if ra.get("pdf_preview_path") or ra.get("png_previews"):
            errors.append("render_status='renderer_unavailable' must not claim rendered pdf/png previews")
    elif rstat == "render_failed":
        if not any(isinstance(u, dict) and "render" in str(u.get("issue_type", "")).lower() for u in (unc if isinstance(unc, list) else [])):
            errors.append("render_status is render_failed but uncertainties lacks renderer notice")

    # 10. Evidence verbatim grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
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

    return {
        "valid": len(errors) == 0,
        "live_allocated_minutes": round(live_minutes_total, 2),
        "talk_duration_minutes": talk_budget,
        "backup_slides": sorted(backup_slide_nums),
        "errors": errors,
        "warnings": warnings,
    }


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
