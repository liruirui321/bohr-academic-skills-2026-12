#!/usr/bin/env python3
"""
Non-deadlocking deterministic validator for product-arena-04-4b82ad21 (Writing 08, V2.2).

Fatal errors (exit 1) ONLY on: missing/invalid/empty result.json, wrong case_id,
empty deliverable, missing/empty required output_contract file, forbidden placeholders,
or hallucinated citation keys not in supplied_references (including empty libraries).
Advisory checks (cliches, laundry-list patterns, unsupported superlatives, missing CARS
moves/bidirectional links, unverified anchors, ungrounded DOIs/numbers/excerpts) emit warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from audit_intro_materials import (  # noqa: E402
    ANCHOR_RE,
    AUTHOR_SEQ_RE,
    CHRONO_SENTENCE_RE,
    CLICHE_PATTERNS,
    CONTRAST_MARKERS_RE,
    DOI_RE,
    MD_CITE_RE,
    SUPERLATIVE_PATTERNS,
    TEX_CITE_RE,
    _is_hidden,
    _load_json_dict,
    discover_case_json,
    discover_input_dir,
    extract_bracket_cites,
    resolve_app_path,
)

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_GAP_BASIS = {"shared_limitation", "uncovered_regime", "conflicting_findings", "author_judgment"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
NUM_CHECK_RE = re.compile(r"(?<![A-Za-z0-9_.])([+-]?\d+(?:\.\d+)?%)(?![A-Za-z0-9_])")
CITE_AY_RE = re.compile(r"\(([A-Z\u4e00-\u9fff][^()]{1,120}?,\s*(?:19|20)\d{2}[a-z]?(?:\s*;\s*[A-Z\u4e00-\u9fff][^()]{1,120}?,\s*(?:19|20)\d{2}[a-z]?)*)\)")
DRAFT_NAME_TOKENS = ("draft", "intro", "related")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_out_dir(explicit: str = "") -> Path:
    if explicit:
        return resolve_app_path(explicit, Path("output"))
    for c in (Path("/app/output"), Path("output"), Path(".")):
        if (c / "result.json").is_file():
            return c
    return Path("/app/output") if Path("/app").exists() else Path("output")


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> tuple[str, set[str]]:
    """Return (full_norm_corpus, allowed_dois_from_ground_truth_only)."""
    chunks: list[str] = []
    doi_chunks: list[str] = []
    if audit_data:
        refs = audit_data.get("supplied_references") or []
        doi_chunks.append(json.dumps(refs, ensure_ascii=False))
        # Exclude draft-derived excerpts from DOI whitelist while keeping full audit for numeric/excerpt checks
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and not _is_hidden(p, input_dir) and p.suffix.lower() in (".json", ".bib", ".ris", ".enw", ".txt", ".md", ".tex", ".csv", ".tsv"):
                try:
                    txt = p.read_text(encoding="utf-8", errors="replace")
                    chunks.append(txt)
                    if not any(tok in p.name.lower() for tok in DRAFT_NAME_TOKENS):
                        doi_chunks.append(txt)
                except OSError:
                    pass
    allowed_dois = {d.lower() for blob in doi_chunks for d in DOI_RE.findall(blob)}
    return norm_cmp(" ".join(chunks)), allowed_dois


def validate(
    case_json_path: Path | None,
    audit_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data, case_err = _load_json_dict(case_json_path)
    if case_err:
        warnings.append(f"{case_err}; skipping case_id/contract check")
    elif not case_json_path or not case_json_path.is_file():
        warnings.append("case.json not found; running schema-flexible validation")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})
    result_path = out_dir / "result.json"
    if not result_path.is_file():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}
    res, res_err = _load_json_dict(result_path)
    if res_err or not res:
        return {"valid": False, "errors": [res_err or "result.json must be a non-empty JSON object"], "warnings": warnings}

    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    body, deliv = res.get("result"), res.get("deliverable")
    other_payload = any(bool(v) for k, v in res.items() if k not in ("case_id", "status", "status_reason", "uncertainties", "evidence", "result", "deliverable"))
    if not (isinstance(body, (dict, list, str)) and body) and not (isinstance(deliv, (dict, list, str)) and deliv) and not other_payload:
        errors.append("Empty deliverable: result.json has no substantive 'result' or 'deliverable' payload")

    body_dict = body if isinstance(body, dict) else {}
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.is_file() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fname not in res and fname not in body_dict:
                warnings.append(f"output_contract field '{fname}' not found")

    audit_data, _ = _load_json_dict(audit_json_path)
    audit_data = audit_data or None

    supplied_refs = [r for r in (audit_data or {}).get("supplied_references", []) if isinstance(r, dict) and r.get("ref_id")]
    if not supplied_refs:
        for rk in ("references", "literature", "papers", "bibliography"):
            for r in (case_data.get(rk) if isinstance(case_data.get(rk), list) else []):
                if isinstance(r, dict) and (rid := r.get("ref_id") or r.get("id") or r.get("key")):
                    supplied_refs.append({**r, "ref_id": str(rid)})
    supplied_ids = {str(r["ref_id"]) for r in supplied_refs}

    cov = body_dict.get("citation_coverage_audit", {})
    if isinstance(cov, dict):
        for cid in cov.get("cited_ref_ids", []):
            if cid not in supplied_ids:
                errors.append(f"Hallucinated citation key '{cid}' in citation_coverage_audit.cited_ref_ids not in supplied_references")
        if cov.get("unverified_or_hallucinated_refs") and res.get("status") == "success":
            errors.append("status cannot be 'success' while unverified_or_hallucinated_refs is non-empty")
    for idx, g in enumerate(body_dict.get("related_work_groups", []) or []):
        if isinstance(g, dict):
            for cid in g.get("ref_ids", []) or []:
                if cid not in supplied_ids and not (not supplied_ids and cid == "none_supplied"):
                    errors.append(f"Hallucinated citation key '{cid}' in related_work_groups[{idx}]")
    for idx, gp in enumerate(body_dict.get("research_gaps", []) or []):
        if isinstance(gp, dict):
            for cid in gp.get("supporting_ref_ids", []) or []:
                if cid not in supplied_ids:
                    errors.append(f"Hallucinated citation key '{cid}' in research_gaps[{idx}].supporting_ref_ids")

    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            warnings.append(f"Missing recommended top-level field '{req_key}'")
    status = res.get("status")
    if status is not None and status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}; recommended: {sorted(ALLOWED_STATUS)}")
    for rk in ("draft_sections", "research_background", "related_work_groups", "research_gaps", "contributions", "citation_coverage_audit"):
        if body_dict and rk not in body_dict:
            warnings.append(f"result missing recommended field '{rk}'")

    drafts = body_dict.get("draft_sections", {})
    intro_txt = str(drafts.get("introduction_text", "")) if isinstance(drafts, dict) else ""
    rw_txt = str(drafts.get("related_work_text", "")) if isinstance(drafts, dict) else ""
    if isinstance(drafts, dict):
        inline_keys: list[str] = []
        for blob in (intro_txt, rw_txt):
            inline_keys.extend(x.strip() for m in TEX_CITE_RE.finditer(blob) for x in m.group(1).split(",") if x.strip())
            inline_keys.extend(m.group(1).strip() for m in MD_CITE_RE.finditer(blob))
            inline_keys.extend(extract_bracket_cites(blob, supplied_ids))
        for cid in dict.fromkeys(inline_keys):
            if cid not in supplied_ids:
                errors.append(f"Hallucinated inline citation key '{cid}' in draft_sections not in supplied_references")
            elif isinstance(cov, dict) and isinstance(cov.get("cited_ref_ids"), list) and cid not in cov["cited_ref_ids"]:
                warnings.append(f"Inline key '{cid}' in draft_sections missing from citation_coverage_audit.cited_ref_ids")
        for m in CITE_AY_RE.finditer(intro_txt + " " + rw_txt):
            for part in m.group(1).split(";"):
                ym = re.match(r"^(.+?),\s*((?:19|20)\d{2})[a-z]?$", part.strip())
                if not ym:
                    continue
                auth_raw, yr = ym.group(1).strip().lower(), ym.group(2)
                surname = re.split(r"[\s,&]+", re.sub(r"\bet\s+al\.?", "", auth_raw).strip())[0]
                if not supplied_ids:
                    errors.append(f"Hallucinated author-year citation '({part.strip()})' with empty supplied_references")
                else:
                    matched = any(
                        str(r.get("year", "")).strip() == yr
                        and (surname in str(r.get("authors") or r.get("author") or r.get("ref_id") or "").lower())
                        for r in supplied_refs
                    )
                    if not matched:
                        errors.append(f"Hallucinated author-year citation '({part.strip()})' not matched in supplied_references")
        if not intro_txt.strip() or not rw_txt.strip():
            warnings.append("draft_sections.introduction_text and related_work_text should both be non-empty")
        for cp in CLICHE_PATTERNS:
            if m := (cp.search(intro_txt) or cp.search(rw_txt)):
                warnings.append(f"Draft contains empty cliche opener: {m.group(0)!r}")
        if len(CHRONO_SENTENCE_RE.findall(rw_txt)) >= 2:
            warnings.append("related_work_text shows chronological year-opener pattern; organize thematically by method/application axis")
        auth_seq = AUTHOR_SEQ_RE.findall(rw_txt)
        if len(auth_seq) >= 3 or (len(auth_seq) >= 2 and not CONTRAST_MARKERS_RE.search(rw_txt)):
            warnings.append("related_work_text shows sequential author-by-author laundry list; synthesize comparative tradeoffs instead")

    if not (audit_data and audit_data.get("verified_superlative_corpus")):
        sup_blob = " ".join([intro_txt, rw_txt, " ".join(str(c.get("claim", "")) for c in body_dict.get("contributions", []) or [] if isinstance(c, dict))])
        for sp in SUPERLATIVE_PATTERNS:
            if sm := sp.search(sup_blob):
                warnings.append(f"Unsupported novelty superlative {sm.group(0)!r} not verified across /input corpus")

    bg, gaps, contribs = body_dict.get("research_background", {}), body_dict.get("research_gaps", []), body_dict.get("contributions", [])
    move1_ok = isinstance(bg, dict) and all(str(bg.get(k, "")).strip() for k in ("problem_statement", "technical_constraints"))
    move2_ok = isinstance(gaps, list) and len(gaps) > 0 and all(isinstance(gp, dict) and (gp.get("basis_type") == "author_judgment" or bool(gp.get("supporting_ref_ids"))) for gp in gaps)
    move3_ok = isinstance(contribs, list) and len(contribs) > 0 and all(isinstance(cb, dict) and bool(str(cb.get("method_or_result_anchor", "")).strip()) for cb in contribs)
    if not (move1_ok and move2_ok and move3_ok):
        warnings.append(f"Incomplete CARS 3-move coverage (move1={move1_ok}, move2={move2_ok}, move3={move3_ok})")

    groups = body_dict.get("related_work_groups", [])
    if isinstance(groups, list):
        for idx, g in enumerate(groups):
            if isinstance(g, dict):
                for req in ("group_id", "theme_label", "comparison_dimension", "tradeoffs_and_limitations"):
                    if not str(g.get(req, "")).strip():
                        warnings.append(f"related_work_groups[{idx}] missing '{req}'")
        if audit_data and len(audit_data.get("thematic_route_clusters") or []) >= 2 and len(groups) < 2:
            warnings.append("Multiple thematic routes exist in supplied refs; organize related_work_groups into >=2 comparative axes")

    contrib_list = contribs if isinstance(contribs, list) else []
    contrib_anchors = {a.lower() for c in contrib_list if isinstance(c, dict) for a in ANCHOR_RE.findall(str(c.get("method_or_result_anchor", "")) + " " + str(c.get("claim", "")))}
    contrib_ids = {str(c.get("contrib_id", "")).lower() for c in contrib_list if isinstance(c, dict) and c.get("contrib_id")}
    contrib_blob = " ".join(f"{c.get('claim', '')} {c.get('addresses_gap_id', '')}" for c in contrib_list if isinstance(c, dict)).lower()
    if isinstance(gaps, list):
        for idx, gp in enumerate(gaps):
            if isinstance(gp, dict):
                if (bt := gp.get("basis_type")) not in ALLOWED_GAP_BASIS:
                    warnings.append(f"research_gaps[{idx}] non-standard basis_type {bt!r}")
                if bt != "author_judgment" and not gp.get("supporting_ref_ids"):
                    warnings.append(f"research_gaps[{idx}] missing supporting_ref_ids")
                how = str(gp.get("how_this_work_addresses", "")).strip()
                if not how:
                    warnings.append(f"research_gaps[{idx}] missing non-empty how_this_work_addresses")
                elif contrib_list:
                    gid = str(gp.get("gap_id", "")).lower()
                    how_anchors = {a.lower() for a in ANCHOR_RE.findall(how)}
                    linked = bool((gid and gid in contrib_blob) or (how_anchors & contrib_anchors) or any(cid in how.lower() for cid in contrib_ids))
                    if not linked:
                        warnings.append(f"research_gaps[{idx}] lacks bidirectional link to contributions[]")

    if isinstance(contribs, list):
        for idx, cb in enumerate(contribs):
            if isinstance(cb, dict) and cb.get("anchor_verified_in_source") is not True:
                warnings.append(f"contributions[{idx}] anchor_verified_in_source is not true")

    if audit_data and audit_data.get("library_empty") and status == "success":
        warnings.append("status='success' while supplied literature library is empty; prefer 'partial'")

    corpus_norm, allowed_dois = collect_corpus(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    if corpus_norm and (intro_txt or rw_txt):
        for num in NUM_CHECK_RE.findall(intro_txt + " " + rw_txt):
            if num.lower() not in corpus_norm:
                warnings.append(f"Numeric value '{num}' in draft not matched in input corpus")
    if intro_txt or rw_txt:
        for doi in DOI_RE.findall(intro_txt + " " + rw_txt):
            if doi.lower() not in allowed_dois:
                warnings.append(f"DOI '{doi}' in draft not matched in supplied bibliography/ground-truth corpus")
    for idx, ev in enumerate(res.get("evidence", []) if isinstance(res.get("evidence"), list) else []):
        if isinstance(ev, dict) and (ex := str(ev.get("verbatim_excerpt", ""))).strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
            warnings.append(f"evidence[{idx}] verbatim_excerpt not verbatim-matched in local corpus")

    return {"valid": not errors, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate Introduction & Related Work result.json.")
    ap.add_argument("--case-json", default="")
    ap.add_argument("--audit-json", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--input-dir", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    in_dir = Path(args.input_dir) if (args.input_dir and Path(args.input_dir).is_dir()) else discover_input_dir(args.input_dir, args.case_json)[0]
    case_path = discover_case_json(args.case_json, in_dir)
    out_dir = discover_out_dir(args.out_dir)
    audit_path = Path(args.audit_json) if args.audit_json else next((c for c in (Path("/app/work/intro_audit.json"), Path.cwd() / "work" / "intro_audit.json") if c.is_file()), None)

    rep = validate(case_path, audit_path, out_dir, in_dir)
    if args.out:
        out_p = resolve_app_path(args.out, Path("work/validation_report.json"))
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
