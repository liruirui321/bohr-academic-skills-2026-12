#!/usr/bin/env python3
"""
Non-deadlocking deterministic validator for product-arena-04-4b82ad21
(Introduction & Related Work Writing).

Fatal errors (exit 1) ONLY on:
  1. Missing / invalid / empty result.json
  2. Wrong case_id when case.json has a non-empty case_id
  3. Empty deliverable (no substantive result/deliverable payload)
  4. Missing or empty file explicitly required by output_contract
  5. Forbidden placeholder stubs (TODO/TBD/FIXME/lorem ipsum/placeholder/[insert)
  6. Hallucinated citation keys not present in supplied_references (when library non-empty)

Advisory checks (clichés, laundry-list patterns, unsupported superlatives, missing CARS
moves, unverified anchors, excerpt/numeric mismatch) emit warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_GAP_BASIS = {"shared_limitation", "uncovered_regime", "conflicting_findings", "author_judgment"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
CLICHE_PATTERNS = [
    re.compile(r"近年来[^。]{0,25}(?:受到|引起|获得)了?广泛关注"),
    re.compile(r"随着[^。]{0,30}的快速发展"),
    re.compile(r"具有重要的理论意义和(?:实际|应用)价值"),
    re.compile(r"in recent years,?\s+[^\.]{0,70}has attracted (?:widespread|extensive|increasing|much) attention", re.I),
    re.compile(r"with the rapid development of", re.I),
    re.compile(r"plays an increasingly important role in", re.I),
]
SUPERLATIVE_PATTERNS = [
    re.compile(r"\bfirst[-\s]+ever\b", re.I),
    re.compile(r"\bunprecedented\b", re.I),
    re.compile(r"\bfirst[-\s]+of[-\s]+its[-\s]+kind\b", re.I),
    re.compile(r"\bfor the first time in history\b", re.I),
    re.compile(r"首次提出|前所未有|填补了国内外空白"),
]
CHRONO_SENTENCE_RE = re.compile(r"(?:^|[.。;；\n]\s*)(?:In\s+(?:19|20)\d{2}[,\s]|(?:19|20)\d{2}\s*年)", re.M)
AUTHOR_SEQ_RE = re.compile(
    r"(?:^|[.。;；\n]\s*)(?:"
    r"(?:[A-Z][A-Za-z0-9-]+(?:\s+(?:et\s+al\.?|[A-Z][A-Za-z0-9-]*)){0,3})\s*\((?:19|20)\d{2}\)"
    r"|(?:Author\s+[A-Z]|[A-Z][A-Za-z-]+(?:\s+et\s+al\.?)?)\s+(?:did|proposed|introduced|developed|studied|presented|used|trained|tested)\b"
    r"|[\u4e00-\u9fff]{2,4}(?:等)?[（(](?:19|20)\d{2}[)）]\s*(?:提出|设计|采用|构建|研究)"
    r")",
    re.M,
)
CONTRAST_MARKERS_RE = re.compile(r"\b(?:whereas|conversely|in contrast|unlike|however|while|tradeoff|trade-off)\b|相比|然而|不同于|相反|权衡", re.I)
NUM_CHECK_RE = re.compile(r"(?<![A-Za-z0-9_.])([+-]?\d+(?:\.\d+)?%)(?![A-Za-z0-9_.])")
TEX_CITE_RE = re.compile(r"\\(?:cite[pt]?|textcite|parencite|autocite)\*?(?:\[[^\]]*\]){0,2}\{([^}]+)\}")
MD_CITE_RE = re.compile(r"\[@([A-Za-z0-9_.:-]+)\]")
BRACKET_CITE_RE = re.compile(r"\[\s*((?:R|Ref|REF|S|B)[A-Za-z0-9_-]*\d+(?:\s*,\s*(?:R|Ref|REF|S|B)[A-Za-z0-9_-]*\d+)*)\s*\]")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    if input_dir:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    return None


def discover_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    for c in (Path("/app/output"), Path("output"), Path(".")):
        if (c / "result.json").exists():
            return c
    return Path("/app/output") if Path("/app").exists() else Path("output")


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if audit_data:
        chunks.append(json.dumps(audit_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".bib", ".ris", ".txt", ".md", ".tex", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path | None,
    audit_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"Could not parse case.json ({exc}); skipping case_id/contract check")
    else:
        warnings.append("case.json not found; running schema-flexible validation")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict) or not res:
        return {"valid": False, "errors": ["result.json must be a non-empty JSON object"], "warnings": warnings}

    # 1. Fatal: case_id mismatch
    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. Fatal: placeholder stubs
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # 3. Fatal: empty deliverable
    body = res.get("result")
    deliv = res.get("deliverable")
    body_nonempty = bool(body) if isinstance(body, (dict, list, str)) else False
    deliv_nonempty = bool(deliv) if isinstance(deliv, (dict, list, str)) else False
    other_payload = any(
        bool(v) for k, v in res.items()
        if k not in ("case_id", "status", "status_reason", "uncertainties", "evidence", "result", "deliverable")
    )
    if not body_nonempty and not deliv_nonempty and not other_payload:
        errors.append("Empty deliverable: result.json has no substantive 'result' or 'deliverable' payload")

    # 4. Fatal: output_contract required files (non-path fields as warnings)
    body_dict = body if isinstance(body, dict) else {}
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                ftype = spec.get("type")
                fval = spec.get("value")
                if ftype == "path" and fval:
                    target_file = out_dir / str(fval)
                    if not target_file.exists() or target_file.stat().st_size == 0:
                        errors.append(f"output_contract missing or empty file: {fval}")
                elif field_name not in res and field_name not in body_dict:
                    warnings.append(f"output_contract field '{field_name}' not found")
            elif field_name not in res and field_name not in body_dict:
                warnings.append(f"output_contract field '{field_name}' recommended")

    # 5. Load audit_data & check Fatal citation hallucination
    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        try:
            audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            audit_data = None

    supplied_ids: set[str] = set()
    if audit_data:
        supplied_ids = {str(r.get("ref_id")) for r in audit_data.get("supplied_references", []) if isinstance(r, dict) and r.get("ref_id")}

    if supplied_ids:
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
                    if cid not in supplied_ids:
                        errors.append(f"Hallucinated citation key '{cid}' in related_work_groups[{idx}]")
        for idx, gp in enumerate(body_dict.get("research_gaps", []) or []):
            if isinstance(gp, dict):
                for cid in gp.get("supporting_ref_ids", []) or []:
                    if cid not in supplied_ids:
                        errors.append(f"Hallucinated citation key '{cid}' in research_gaps[{idx}].supporting_ref_ids")

    # --- Advisory warnings below (non-deadlocking, exit 0) ---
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
    intro_txt = ""
    rw_txt = ""
    if isinstance(drafts, dict):
        intro_txt = str(drafts.get("introduction_text", ""))
        rw_txt = str(drafts.get("related_work_text", ""))
        if supplied_ids:
            inline_keys: list[str] = []
            for blob in (intro_txt, rw_txt):
                for tm in TEX_CITE_RE.finditer(blob):
                    inline_keys.extend(x.strip() for x in tm.group(1).split(",") if x.strip())
                for mm in MD_CITE_RE.finditer(blob):
                    inline_keys.append(mm.group(1).strip())
                for bm in BRACKET_CITE_RE.finditer(blob):
                    inline_keys.extend(x.strip() for x in bm.group(1).split(",") if x.strip())
            for cid in dict.fromkeys(inline_keys):
                if cid not in supplied_ids:
                    errors.append(f"Hallucinated inline citation key '{cid}' in draft_sections not in supplied_references")
        if not intro_txt.strip() or not rw_txt.strip():
            warnings.append("draft_sections.introduction_text and related_work_text should both be non-empty")
        for cp in CLICHE_PATTERNS:
            m = cp.search(intro_txt) or cp.search(rw_txt)
            if m:
                warnings.append(f"Draft contains empty cliche opener: {m.group(0)!r}")
        # Laundry-list checks
        if len(CHRONO_SENTENCE_RE.findall(rw_txt)) >= 2:
            warnings.append("related_work_text shows chronological year-opener pattern; organize thematically by method/application axis")
        auth_seq = AUTHOR_SEQ_RE.findall(rw_txt)
        if len(auth_seq) >= 3 or (len(auth_seq) >= 2 and not CONTRAST_MARKERS_RE.search(rw_txt)):
            warnings.append("related_work_text shows sequential author-by-author laundry list; synthesize comparative tradeoffs instead")

    # Unsupported novelty superlatives check
    verified_sup = bool(audit_data and audit_data.get("verified_superlative_corpus"))
    if not verified_sup:
        sup_blob = " ".join([
            intro_txt,
            rw_txt,
            " ".join(str(c.get("claim", "")) for c in body_dict.get("contributions", []) or [] if isinstance(c, dict)),
        ])
        for sp in SUPERLATIVE_PATTERNS:
            sm = sp.search(sup_blob)
            if sm:
                warnings.append(f"Unsupported novelty superlative {sm.group(0)!r} not verified across /input corpus")

    # CARS 3-move structural check
    bg = body_dict.get("research_background", {})
    gaps = body_dict.get("research_gaps", [])
    contribs = body_dict.get("contributions", [])
    move1_ok = isinstance(bg, dict) and all(str(bg.get(k, "")).strip() for k in ("problem_statement", "technical_constraints"))
    move2_ok = isinstance(gaps, list) and len(gaps) > 0 and all(
        isinstance(gp, dict) and (gp.get("basis_type") == "author_judgment" or bool(gp.get("supporting_ref_ids")))
        for gp in gaps
    )
    move3_ok = isinstance(contribs, list) and len(contribs) > 0 and all(
        isinstance(cb, dict) and bool(str(cb.get("method_or_result_anchor", "")).strip())
        for cb in contribs
    )
    if not (move1_ok and move2_ok and move3_ok):
        warnings.append(f"Incomplete CARS 3-move coverage (move1={move1_ok}, move2={move2_ok}, move3={move3_ok})")

    groups = body_dict.get("related_work_groups", [])
    if isinstance(groups, list):
        for idx, g in enumerate(groups):
            if isinstance(g, dict):
                for req in ("group_id", "theme_label", "comparison_dimension", "tradeoffs_and_limitations"):
                    if not str(g.get(req, "")).strip():
                        warnings.append(f"related_work_groups[{idx}] missing '{req}'")

    if isinstance(gaps, list):
        for idx, gp in enumerate(gaps):
            if isinstance(gp, dict):
                bt = gp.get("basis_type")
                if bt not in ALLOWED_GAP_BASIS:
                    warnings.append(f"research_gaps[{idx}] non-standard basis_type {bt!r}")
                if bt != "author_judgment" and not gp.get("supporting_ref_ids"):
                    warnings.append(f"research_gaps[{idx}] missing supporting_ref_ids")

    if isinstance(contribs, list):
        for idx, cb in enumerate(contribs):
            if isinstance(cb, dict) and cb.get("anchor_verified_in_source") is not True:
                warnings.append(f"contributions[{idx}] anchor_verified_in_source is not true")

    if audit_data and audit_data.get("library_empty") and status == "success":
        warnings.append("status='success' while supplied literature library is empty; prefer 'partial'")

    corpus_norm = collect_corpus(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    if corpus_norm and (intro_txt or rw_txt):
        for num in NUM_CHECK_RE.findall(intro_txt + " " + rw_txt):
            if num.lower() not in corpus_norm:
                warnings.append(f"Numeric value '{num}' in draft not matched in input corpus")

    evidence = res.get("evidence", [])
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if isinstance(ev, dict):
                ex = str(ev.get("verbatim_excerpt", ""))
                if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                    warnings.append(f"evidence[{idx}] verbatim_excerpt not verbatim-matched in local corpus")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Introduction & Related Work result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    out_dir = discover_out_dir(args.out_dir)
    audit_path = Path(args.audit_json) if args.audit_json else None

    rep = validate(case_path, audit_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
