#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-ad3e9357
(Patent & Technical Literature Search).

Enforces case_id, output_contract compliance, patent number role separation,
honest unknown current official legal status without live registry data,
non-exhaustive family / non-equal claim scope boundaries, source-located claims,
zero FTO/infringement advice, OCR boundary retention, authorization tiers,
and verbatim evidence grounding.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_ROLES = {"application", "publication", "grant", "priority", "unknown"}
ALLOWED_CLAIM_VERSIONS = {"application", "granted", "amended", "unverified_ocr"}
ALLOWED_TIERS = {"green", "yellow", "red"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FTO_BANNED_RE = re.compile(
    r"\b(?:freedom[- ]to[- ]operate\s+(?:is\s+)?cleared|does\s+not\s+infringe|will\s+infringe|patent\s+is\s+(?:valid|invalid)\s+under\s+law|legal\s+clearance\s+granted)\b",
    re.I,
)
KIND_MISMATCH_GRANT_RE = re.compile(r"^(?:US|WO|EP|CN|JP|KR)\d+(?:A\d?|U1)$", re.I)
KIND_MISMATCH_PUB_RE = re.compile(r"^(?:US|EP|CN|JP|KR)\d+(?:B\d?|C\d?)$", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_norm(input_dir: Path | None, corpus_index: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if corpus_index:
        chunks.append(json.dumps(corpus_index, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    corpus_index_path: Path | None,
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

    # 2. Top-level fields & status
    for req in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req not in res:
            errors.append(f"Missing top-level field '{req}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty string")

    # 3. Placeholder & FTO/infringement ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FTO_BANNED_RE.search(raw_dump):
        errors.append("Output contains forbidden FTO/infringement/validity legal conclusion")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    corpus_idx = json.loads(corpus_index_path.read_text(encoding="utf-8")) if (corpus_index_path and corpus_index_path.exists()) else None

    # 4. Patent number normalization & pub/grant separation
    norm_pats = body.get("normalized_patents", [])
    if not isinstance(norm_pats, list):
        errors.append("result.normalized_patents must be a list")
    else:
        for idx, np in enumerate(norm_pats):
            if not isinstance(np, dict):
                errors.append(f"normalized_patents[{idx}] must be an object")
                continue
            role = np.get("number_role")
            cid = str(np.get("canonical_id", ""))
            if role not in ALLOWED_ROLES:
                errors.append(f"normalized_patents[{idx}] invalid number_role {role!r}")
            if role == "grant" and (KIND_MISMATCH_GRANT_RE.match(cid) or str(np.get("kind_code", "")).upper().startswith("A")):
                errors.append(f"normalized_patents[{idx}] conflated publication number {cid!r} as role 'grant'")
            if role == "publication" and (KIND_MISMATCH_PUB_RE.match(cid) or str(np.get("kind_code", "")).upper().startswith(("B", "C"))):
                errors.append(f"normalized_patents[{idx}] conflated grant number {cid!r} as role 'publication'")

    # 5. Family analysis boundary (no false exhaustive family or equal claim scope)
    fam = body.get("family_analysis", {})
    if not isinstance(fam, dict):
        errors.append("result.family_analysis must be an object")
    else:
        if fam.get("is_exhaustive_family") is True and (corpus_idx is None or not corpus_idx.get("corpus_boundary", {}).get("observed_links_exhaustive_family")):
            errors.append("family_analysis.is_exhaustive_family cannot be True on finite local corpus")
        if fam.get("equal_claim_scope_assumed") is True:
            errors.append("family_analysis.equal_claim_scope_assumed cannot be True")

    # 6. Legal status honesty (cannot claim active/in_force without live official verification)
    ls_list = body.get("legal_status_records", [])
    live_ok = bool(corpus_idx and corpus_idx.get("corpus_boundary", {}).get("current_official_legal_status_live_checked"))
    if isinstance(ls_list, list):
        for idx, ls in enumerate(ls_list):
            if not isinstance(ls, dict):
                continue
            for req in ("canonical_id", "current_official_legal_status", "status_source", "query_date"):
                if not str(ls.get(req, "")).strip():
                    errors.append(f"legal_status_records[{idx}] missing '{req}'")
            cur_st = str(ls.get("current_official_legal_status", "")).lower()
            if not live_ok and cur_st not in ("unknown", "not_verified_live"):
                errors.append(
                    f"legal_status_records[{idx}] claims current_official_legal_status={cur_st!r} without live official registry verification"
                )

    # 7. Claims version & source locator check
    claims = body.get("claims_analysis", [])
    if isinstance(claims, list):
        for idx, cl in enumerate(claims):
            if not isinstance(cl, dict):
                continue
            if cl.get("claim_version") not in ALLOWED_CLAIM_VERSIONS:
                errors.append(f"claims_analysis[{idx}] invalid claim_version {cl.get('claim_version')!r}")
            if not str(cl.get("source_document_id", "")).strip():
                errors.append(f"claims_analysis[{idx}] missing source_document_id")
            pg = cl.get("page")
            if not isinstance(pg, int) or pg < 1:
                errors.append(f"claims_analysis[{idx}] page must be positive integer")

    # 8. Authorization tier check
    auth_bounds = body.get("authorization_boundaries", [])
    if isinstance(auth_bounds, list):
        for idx, ab in enumerate(auth_bounds):
            if isinstance(ab, dict) and ab.get("access_tier") not in ALLOWED_TIERS:
                errors.append(f"authorization_boundaries[{idx}] invalid access_tier {ab.get('access_tier')!r}")

    # 9. OCR boundary retention check
    unc = res.get("uncertainties", [])
    if corpus_idx:
        has_ocr_boundary = any(
            d.get("needs_ocr_pages") or d.get("garbled_pages")
            for d in corpus_idx.get("pdf_documents", [])
        )
        if has_ocr_boundary and not any(
            isinstance(u, dict) and "ocr" in str(u.get("issue_type", "")).lower()
            for u in (unc if isinstance(unc, list) else [])
        ):
            errors.append("PDF documents have needs_ocr/garbled pages, but uncertainties lacks OCR boundary notice")

    # 10. Evidence verbatim grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_norm(input_dir or case_json_path.parent, corpus_idx)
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
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local input/corpus index")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate patent & technical literature result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--corpus-index", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.corpus_index) if args.corpus_index else None,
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
