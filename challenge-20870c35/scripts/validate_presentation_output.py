#!/usr/bin/env python3
"""Deterministic output, contract-purity, and provenance validator for challenge-20870c35."""

from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from deck_common import (
    FIG_TABLE_RE,
    METRIC_RE,
    discover_case_json,
    discover_input_dir,
    load_json,
    norm_cmp,
    write_json,
)

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_STRENGTH = {"strong", "moderate", "preliminary", "limitation", "framing"}
ALLOWED_STAGES = {"hook_gap", "method_design", "quantitative_evidence", "ablation_limitation", "takeaway", "backup_qa"}
ALLOWED_ROLES = {"core_visual", "core_text", "backup_qa"}
ALLOWED_RENDER_STATUS = {"rendered", "renderer_unavailable", "render_failed"}
ALLOWED_AUDIENCE_LEVELS = {"specialist_conference", "interdisciplinary", "thesis_defense", "lab_group_meeting"}
TOP_LEVEL_KEYS = {"case_id", "status", "status_reason", "result", "evidence", "uncertainties"}

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
GENERIC_CLAIM_RE = re.compile(r"^(?:introduction|background|methods?|methodology|results?|discussion|conclusion|summary|overview|references?|q&a)\.?$", re.I)
HYPE_RE = re.compile(
    r"\b(?:revolutioniz(?:e|es|ing)|completely\s+solves?|dramatically\s+outperforms?\s+all|"
    r"groundbreaking\s+breakthrough|unprecedented\s+perfection|universally\s+superior)\b",
    re.I,
)


def token_jaccard(a: str, b: str) -> float:
    sa, sb = set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", (a or "").lower())), set(re.findall(r"[a-z0-9\u4e00-\u9fff]+", (b or "").lower()))
    return len(sa & sb) / len(sa | sb) if (sa and sb) else 0.0


def _read_text_files(root: Path | None, exclude: set[str]) -> list[str]:
    if not root or not root.exists():
        return []
    out: list[str] = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name.lower() not in exclude and p.suffix.lower() in (".json", ".txt", ".md", ".csv", ".tsv"):
            try:
                out.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    return out


def collect_corpus(input_dir: Path | None, brief_data: dict[str, Any] | None) -> tuple[str, set[str]]:
    doc_chunks = [
        str(pg["text"])
        for doc in (brief_data.get("source_documents") or [] if brief_data else []) if isinstance(doc, dict)
        for pg in (doc.get("pages") or []) if isinstance(pg, dict) and pg.get("text")
    ]
    corpus_chunks = doc_chunks + ([str(brief_data["task_excerpt"])] if brief_data and brief_data.get("task_excerpt") else []) + _read_text_files(input_dir, set())
    metric_chunks = doc_chunks + ([str(m) for m in (brief_data.get("source_metrics") or [])] if brief_data else []) + _read_text_files(input_dir, {"case.json", "task.md", "presentation_brief.json", "slide_plan.json"})
    joined_nums = re.sub(r"(?<=\d),(?=\d{3}\b)", "", " ".join(metric_chunks))
    return norm_cmp(" ".join(corpus_chunks)), set(re.findall(r"-?\d+(?:\.\d+)?", joined_nums))


def _resolve_out_file(raw_path: str, out_dir: Path) -> Path:
    p = Path(raw_path)
    if p.is_absolute():
        return p
    cand = out_dir / p
    return cand if cand.exists() else (out_dir / p.name if (out_dir / p.name).exists() else cand)


def inspect_pptx_zip(pptx_path: Path) -> tuple[bool, int, str]:
    if not pptx_path.exists() or pptx_path.stat().st_size == 0:
        return False, 0, f"Missing or empty PPTX: {pptx_path}"
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = zf.namelist()
            if "ppt/presentation.xml" not in names:
                return False, 0, "Invalid PPTX OOXML: missing ppt/presentation.xml"
            return True, sum(1 for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)), ""
    except zipfile.BadZipFile:
        return False, 0, f"Corrupt PPTX ZIP file: {pptx_path}"


def _check_contract_and_sidecars(res: dict[str, Any], contract: Any, out_dir: Path, pptx_rel: str, errors: list[str]) -> None:
    allowed_names = {"result.json", Path(pptx_rel).name, "_tmp_brief.json"}
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if not isinstance(spec, dict):
                continue
            if spec.get("type") == "path":
                if fname in res or (spec.get("value") and str(spec["value"]) in res):
                    errors.append(f"output_contract path spec '{fname}' must not be copied as a top-level key in result.json")
                if spec.get("value"):
                    allowed_names.add(Path(str(spec["value"])).name)
                    if spec.get("required", False):
                        tf = out_dir / str(spec["value"])
                        if not tf.exists() or tf.stat().st_size == 0:
                            errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif spec.get("required", False) and fname not in res and fname not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {fname}")

    if extra_keys := sorted(set(res.keys()) - TOP_LEVEL_KEYS):
        errors.append(f"Non-symmetric top-level keys in result.json: {extra_keys}")
    for child in sorted(out_dir.iterdir()):
        if not child.name.startswith(".") and not (child.is_dir() and child.name == "previews") and child.name not in allowed_names:
            errors.append(f"Unrequested sidecar in output dir: {child.name}")


def _validate_slide(idx: int, sl: Any, ctx: dict[str, Any], errors: list[str]) -> float:
    if not isinstance(sl, dict):
        errors.append(f"slides[{idx}] must be an object")
        return 0.0
    for req in ("slide_number", "layout_name", "title", "key_claim", "evidence_strength", "speaker_notes"):
        if req not in sl or (isinstance(sl[req], str) and not sl[req].strip()):
            errors.append(f"slides[{idx}] missing non-empty '{req}'")
    if sl.get("evidence_strength") not in ALLOWED_STRENGTH:
        errors.append(f"slides[{idx}] invalid evidence_strength {sl.get('evidence_strength')!r}")
    if ctx["allowed_layouts"] and str(sl.get("layout_name", "")).strip().lower() not in ctx["allowed_layouts"]:
        errors.append(f"slides[{idx}] layout_name {sl.get('layout_name')!r} not in template layouts {sorted(ctx['allowed_layouts'])}")

    nstage, srole, is_bk = sl.get("narrative_stage"), sl.get("slide_role"), sl.get("is_backup")
    if nstage not in ALLOWED_STAGES:
        errors.append(f"slides[{idx}] invalid or missing narrative_stage {nstage!r}")
    if srole not in ALLOWED_ROLES:
        errors.append(f"slides[{idx}] invalid or missing slide_role {srole!r}")
    if not isinstance(is_bk, bool):
        errors.append(f"slides[{idx}] missing boolean 'is_backup'")
        is_bk = srole == "backup_qa" or nstage == "backup_qa"
    elif is_bk != (srole == "backup_qa" and nstage == "backup_qa") or (not is_bk and (srole == "backup_qa" or nstage == "backup_qa")):
        errors.append(f"slides[{idx}] backup flag/role/stage mismatch")

    live_add, alloc = 0.0, sl.get("allocated_minutes")
    if not isinstance(alloc, (int, float)) or alloc < 0:
        errors.append(f"slides[{idx}] missing valid non-negative numeric 'allocated_minutes'")
    elif is_bk:
        ctx["backup_slide_nums"].add(int(sl.get("slide_number") or (idx + 1)))
        if alloc > 0:
            errors.append(f"slides[{idx}] backup slide must have allocated_minutes == 0 (excluded from live budget)")
    else:
        if alloc <= 0:
            errors.append(f"slides[{idx}] live core slide must have allocated_minutes > 0")
        live_add = float(alloc)

    claim = str(sl.get("key_claim") or "").strip()
    if claim:
        if GENERIC_CLAIM_RE.match(claim):
            errors.append(f"slides[{idx}] key_claim {claim!r} is a generic topic label, not an active claim")
        cnorm = norm_cmp(claim)
        if cnorm in ctx["seen_claims"]:
            errors.append(f"slides[{idx}] duplicates key_claim from slide {ctx['seen_claims'][cnorm]}")
        else:
            ctx["seen_claims"][cnorm] = int(sl.get("slide_number") or (idx + 1))

    raw_bullets = sl.get("on_slide_bullets", [])
    if not isinstance(raw_bullets, list):
        errors.append(f"slides[{idx}] on_slide_bullets must be an array")
        raw_bullets = []
    if len(raw_bullets) > 5:
        errors.append(f"slides[{idx}] is overstuffed ({len(raw_bullets)} bullets > max 5)")
    errors.extend(f"slides[{idx}] bullet[{b_i}] is overstuffed ({len(str(b_txt))} chars > 140)" for b_i, b_txt in enumerate(raw_bullets) if len(str(b_txt)) > 140)

    bullets, notes = " ".join(str(b) for b in raw_bullets), str(sl.get("speaker_notes", ""))
    if not notes.strip():
        errors.append(f"slides[{idx}] speaker_notes cannot be empty")
    elif bullets.strip() and (norm_cmp(notes) == norm_cmp(bullets) or token_jaccard(notes, bullets) > 0.72):
        errors.append(f"slides[{idx}] speaker_notes duplicates on_slide_bullets instead of providing spoken narrative")

    refs = sl.get("evidence_refs") or sl.get("source_mappings") or []
    if not isinstance(refs, list) or not refs:
        errors.append(f"slides[{idx}] must include non-empty evidence_refs or source_mappings")
        refs = []
    else:
        for r_i, ref in enumerate(refs):
            if not isinstance(ref, dict):
                errors.append(f"slides[{idx}] ref[{r_i}] must be an object")
                continue
            errors.extend(f"slides[{idx}] ref[{r_i}] missing non-empty '{rk}'" for rk in ("source_document_id", "locator", "verbatim_excerpt") if not str(ref.get(rk) or "").strip())
            ex = str(ref.get("verbatim_excerpt") or "")
            if ex.strip() and ctx["corpus_norm"] and norm_cmp(ex) not in ctx["corpus_norm"]:
                errors.append(f"slides[{idx}] ref[{r_i}] verbatim_excerpt is not grounded in /input corpus")

    slide_surface = f"{claim} {bullets}"
    errors.extend(f"slides[{idx}] contains ungrounded hype phrasing {hm.group(0)!r}" for hm in HYPE_RE.finditer(slide_surface) if ctx["corpus_norm"] and norm_cmp(hm.group(0)) not in ctx["corpus_norm"])
    if ctx["source_num_tokens"]:
        for mm in METRIC_RE.finditer(slide_surface):
            tok = mm.group(0).strip()
            cores = [m.replace(",", "") for m in re.findall(r"-?\d+(?:,\d{3})*(?:\.\d+)?", tok)]
            if ctx["talk_budget"] > 0 and re.fullmatch(r"\d+(?:\.\d+)?\s*min", tok, re.I) and cores and abs(float(cores[0]) - ctx["talk_budget"]) < 1e-6:
                continue
            if cores and not all(c in ctx["source_num_tokens"] for c in cores):
                errors.append(f"slides[{idx}] contains ungrounded metric claim {tok!r} absent from /input sources")

    refs_joined = re.sub(r"\s+", " ", " ".join(f"{r.get('locator', '')} {r.get('verbatim_excerpt', '')}" for r in refs if isinstance(r, dict)).lower()).replace("figure", "fig").replace(".", "")
    for ft in set([str(x) for x in sl.get("figure_table_refs", []) if str(x).strip()] + FIG_TABLE_RE.findall(slide_surface)):
        if re.sub(r"\s+", " ", ft.strip().lower()).replace("figure", "fig").replace(".", "") not in refs_joined:
            errors.append(f"slides[{idx}] references {ft!r} without matching locator/excerpt in evidence_refs/source_mappings")
    return live_add


def validate(case_json_path: Path, brief_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    errors, warnings = [], []
    if not case_json_path.exists():
        return {"valid": False, "errors": [f"Missing case.json at {case_json_path}"], "warnings": []}
    case_data = load_json(case_json_path)
    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": []}
    try:
        res = load_json(result_path)
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    if res.get("case_id") != case_data.get("case_id", ""):
        errors.append(f"case_id mismatch: expected {case_data.get('case_id', '')!r}, got {res.get('case_id')!r}")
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
    ra = body.get("render_artifacts", {}) if isinstance(body.get("render_artifacts"), dict) else {}
    pptx_rel = str(ra.get("pptx_path") or "presentation.pptx")
    _check_contract_and_sidecars(res, case_data.get("output_contract", {}), out_dir, pptx_rel, errors)

    brief_data = load_json(brief_json_path) if (brief_json_path and brief_json_path.exists()) else None
    corpus_norm, source_num_tokens = collect_corpus(input_dir or case_json_path.parent, brief_data)

    slides = body.get("slides", [])
    if status == "cannot_determine" and isinstance(slides, list) and not slides:
        if not res.get("uncertainties"):
            errors.append("status='cannot_determine' with empty slides requires non-empty uncertainties[]")
        return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}

    ok_zip, pptx_slides_n, zip_err = inspect_pptx_zip(_resolve_out_file(pptx_rel, out_dir))
    if not ok_zip:
        errors.append(zip_err)
    if not isinstance(slides, list) or not slides:
        errors.append("result.slides must be a non-empty list")
        slides = []
    elif ok_zip and len(slides) != pptx_slides_n:
        errors.append(f"result.slides count ({len(slides)}) != actual PPTX slide count ({pptx_slides_n})")

    for key, op in (("slide_count", "eq"), ("min_slides", "lt"), ("max_slides", "gt")):
        val = case_data.get(key)
        if isinstance(val, int) and ((op == "eq" and len(slides) != val) or (op == "lt" and len(slides) < val) or (op == "gt" and len(slides) > val)):
            errors.append(f"Slide count ({len(slides)}) violates case.json {key} ({val})")

    pbs = body.get("presentation_brief_summary", {})
    if not isinstance(pbs, dict):
        errors.append("result.presentation_brief_summary must be an object")
        pbs = {}
    if pbs.get("audience_level") is not None and pbs.get("audience_level") not in ALLOWED_AUDIENCE_LEVELS:
        errors.append(f"Invalid audience_level {pbs.get('audience_level')!r}")
    talk_budget = float(case_data.get("talk_duration_minutes") or case_data.get("duration_minutes") or pbs.get("talk_duration_minutes") or pbs.get("duration_minutes") or 0)

    ctx: dict[str, Any] = {
        "allowed_layouts": {str(lay["name"]).strip().lower() for td in (brief_data.get("pptx_templates_or_decks") or [] if brief_data else []) for lay in td.get("slide_layouts", []) if lay.get("name")},
        "corpus_norm": corpus_norm,
        "source_num_tokens": source_num_tokens,
        "talk_budget": talk_budget,
        "seen_claims": {},
        "backup_slide_nums": set(),
    }
    live_minutes_total = sum(_validate_slide(idx, sl, ctx, errors) for idx, sl in enumerate(slides))
    if talk_budget > 0 and live_minutes_total > talk_budget + 1e-6:
        errors.append(f"Live slide time allocation ({round(live_minutes_total, 2)} min) exceeds talk_duration_minutes ({talk_budget} min)")

    qa = body.get("qa_prep", [])
    if not isinstance(qa, list) or not qa:
        errors.append("result.qa_prep must contain at least one anticipated Q&A entry")
    elif ctx["backup_slide_nums"]:
        qa_targets = {str(item.get("target_slide")) for item in qa if isinstance(item, dict)}
        warnings.extend(f"Backup slide #{b} is not cross-referenced by qa_prep[].target_slide" for b in sorted(ctx["backup_slide_nums"]) if str(b) not in qa_targets)

    rstat, unc = ra.get("render_status"), res.get("uncertainties", [])
    if rstat not in ALLOWED_RENDER_STATUS:
        errors.append(f"render_artifacts.render_status invalid: {rstat!r}")
    elif rstat == "rendered":
        pdf_res = _resolve_out_file(str(ra["pdf_preview_path"]), out_dir) if ra.get("pdf_preview_path") else None
        if not pdf_res or not pdf_res.exists() or pdf_res.stat().st_size == 0:
            errors.append("render_status='rendered' but pdf_preview_path is missing or empty")
        pngs = ra.get("png_previews", [])
        if not isinstance(pngs, list) or not all(_resolve_out_file(str(p), out_dir).exists() and _resolve_out_file(str(p), out_dir).stat().st_size > 0 for p in pngs):
            errors.append("render_status='rendered' but one or more png_previews do not exist")
    elif rstat == "renderer_unavailable" and (ra.get("pdf_preview_path") or ra.get("png_previews")):
        errors.append("render_status='renderer_unavailable' must not claim rendered pdf/png previews")
    elif rstat == "render_failed" and not any(isinstance(u, dict) and "render" in str(u.get("issue_type", "")).lower() for u in (unc if isinstance(unc, list) else [])):
        errors.append("render_status is render_failed but uncertainties lacks renderer notice")

    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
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

    return {"valid": len(errors) == 0, "live_allocated_minutes": round(live_minutes_total, 2), "talk_duration_minutes": talk_budget, "backup_slides": sorted(ctx["backup_slide_nums"]), "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate academic presentation deliverables and result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--brief-json", default="")
    parser.add_argument("--out-dir", default="/app/output")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    case_p = discover_case_json(args.case_json, args.input_dir)
    in_p = discover_input_dir(args.input_dir, case_p)
    rep = validate(case_p, Path(args.brief_json) if args.brief_json else None, Path(args.out_dir), in_p)
    if args.out:
        write_json(Path(args.out), rep)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
