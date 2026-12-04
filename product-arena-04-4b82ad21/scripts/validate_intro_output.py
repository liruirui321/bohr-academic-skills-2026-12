#!/usr/bin/env python3
"""
10-point deterministic validator for product-arena-04-4b82ad21
(Introduction & Related Work Writing).

Checks:
1. case_id exact match
2. output_contract required files & fields
3. Top-level keys & allowed status
4. Placeholder ban (TODO/TBD/FIXME/lorem ipsum/placeholder)
5. Empty cliché opener ban in generated introduction_text / related_work_text
6. Four-pillar structural completeness (background, related_work_groups, research_gaps, contributions)
7. Thematic grouping rule (groups must specify comparison_dimension & tradeoffs_and_limitations)
8. Gap derivation rule (each gap must bind supporting_ref_ids or explicitly mark basis_type='author_judgment')
9. Contribution-to-evidence alignment & zero hallucinated citations against supplied references
10. Evidence verbatim_excerpt grounding & uncertainty honesty when library is empty or anchors unverified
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
    re.compile(r"近年来[^。]{0,20}(?:受到|引起|获得)了?广泛关注"),
    re.compile(r"随着[^。]{0,25}的快速发展"),
    re.compile(r"in recent years,?\s+[^\.]{0,60}has attracted (?:widespread|extensive|increasing|much) attention", re.I),
    re.compile(r"with the rapid development of", re.I),
    re.compile(r"plays an increasingly important role in", re.I),
]


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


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
    case_json_path: Path,
    audit_json_path: Path | None,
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

    # 1. case_id
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            ftype = spec.get("type")
            fval = spec.get("value")
            if ftype == "path" and fval:
                target_file = out_dir / str(fval)
                if not target_file.exists() or target_file.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {fval}")
            elif field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 3. Top-level keys & status
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # 5. Cliché opener ban in draft_sections
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    for rk in (
        "draft_sections",
        "research_background",
        "related_work_groups",
        "research_gaps",
        "contributions",
        "citation_coverage_audit",
    ):
        if rk not in body:
            errors.append(f"result missing required field '{rk}'")

    drafts = body.get("draft_sections", {})
    if isinstance(drafts, dict):
        intro_txt = str(drafts.get("introduction_text", ""))
        rw_txt = str(drafts.get("related_work_text", ""))
        if not intro_txt.strip() or not rw_txt.strip():
            errors.append("draft_sections.introduction_text and related_work_text must both be non-empty")
        for cp in CLICHE_PATTERNS:
            m = cp.search(intro_txt) or cp.search(rw_txt)
            if m:
                errors.append(f"Draft contains empty cliche opener: {m.group(0)!r}")
        if drafts.get("output_file"):
            df = out_dir / str(drafts["output_file"])
            if not df.exists() or df.stat().st_size == 0:
                errors.append(f"draft_sections.output_file missing or empty: {drafts['output_file']}")

    # 6 & 7. Research background & Thematic grouping
    bg = body.get("research_background", {})
    if isinstance(bg, dict):
        for k in ("problem_statement", "technical_constraints", "why_now"):
            if not str(bg.get(k, "")).strip():
                errors.append(f"research_background missing non-empty '{k}'")

    groups = body.get("related_work_groups", [])
    if status in ("success", "partial") and (not isinstance(groups, list) or len(groups) == 0):
        errors.append("related_work_groups must be non-empty")
    if isinstance(groups, list):
        for idx, g in enumerate(groups):
            if not isinstance(g, dict):
                errors.append(f"related_work_groups[{idx}] must be an object")
                continue
            for req in ("group_id", "theme_label", "comparison_dimension", "tradeoffs_and_limitations"):
                if not str(g.get(req, "")).strip():
                    errors.append(f"related_work_groups[{idx}] missing non-empty '{req}'")
            if not isinstance(g.get("ref_ids"), list) or len(g["ref_ids"]) == 0:
                errors.append(f"related_work_groups[{idx}].ref_ids must be a non-empty list")

    # 8. Research gaps derivation
    gaps = body.get("research_gaps", [])
    if status in ("success", "partial") and (not isinstance(gaps, list) or len(gaps) == 0):
        errors.append("research_gaps must be non-empty")
    if isinstance(gaps, list):
        for idx, gp in enumerate(gaps):
            if not isinstance(gp, dict):
                errors.append(f"research_gaps[{idx}] must be an object")
                continue
            bt = gp.get("basis_type")
            if bt not in ALLOWED_GAP_BASIS:
                errors.append(f"research_gaps[{idx}] invalid basis_type {bt!r}")
            for req in ("gap_id", "gap_statement", "how_this_work_addresses"):
                if not str(gp.get(req, "")).strip():
                    errors.append(f"research_gaps[{idx}] missing non-empty '{req}'")
            srefs = gp.get("supporting_ref_ids", [])
            if bt != "author_judgment" and (not isinstance(srefs, list) or len(srefs) == 0):
                errors.append(f"research_gaps[{idx}] with basis_type={bt!r} requires non-empty supporting_ref_ids")

    # 9. Contributions & citation coverage against audit_data
    contribs = body.get("contributions", [])
    if status in ("success", "partial") and (not isinstance(contribs, list) or len(contribs) == 0):
        errors.append("contributions must be non-empty")
    unverified_contrib = False
    if isinstance(contribs, list):
        for idx, cb in enumerate(contribs):
            if not isinstance(cb, dict):
                errors.append(f"contributions[{idx}] must be an object")
                continue
            for req in ("contrib_id", "claim", "method_or_result_anchor"):
                if not str(cb.get(req, "")).strip():
                    errors.append(f"contributions[{idx}] missing non-empty '{req}'")
            if cb.get("anchor_verified_in_source") is not True:
                unverified_contrib = True

    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        supplied_ids = {r.get("ref_id") for r in audit_data.get("supplied_references", []) if isinstance(r, dict)}
        cov = body.get("citation_coverage_audit", {})
        if isinstance(cov, dict):
            for cid in cov.get("cited_ref_ids", []):
                if supplied_ids and cid not in supplied_ids:
                    errors.append(f"Hallucinated/unsupplied citation '{cid}' in citation_coverage_audit.cited_ref_ids")
            if cov.get("unverified_or_hallucinated_refs") and status == "success":
                errors.append("status cannot be 'success' while unverified_or_hallucinated_refs is non-empty")
        if audit_data.get("library_empty") and status == "success":
            errors.append("status cannot be 'success' when supplied literature library is empty")

    # 10. Evidence grounding & uncertainty honesty
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus(input_dir or case_json_path.parent, audit_data)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/audit corpus")

    unc = res.get("uncertainties", [])
    if unverified_contrib and status == "success" and (not isinstance(unc, list) or len(unc) == 0):
        errors.append("status cannot be 'success' with empty uncertainties when a contribution anchor is unverified")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Introduction & Related Work result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--audit-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.audit_json) if args.audit_json else None,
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
