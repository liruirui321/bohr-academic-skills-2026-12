#!/usr/bin/env python3
"""
Zero-deadlock validator for product-arena-04-4b82ad21 (Introduction & Related Work Writing).

Fatal errors (exit 1) ONLY on:
  1. Missing or invalid JSON in result.json
  2. Wrong case_id when case.json provides a non-empty case_id
  3. Empty deliverable / empty result payload
  4. Missing or empty file explicitly required by output_contract
  5. Forbidden placeholder stubs (TODO/TBD/FIXME/lorem ipsum/placeholder)

All cliché, chronological-list, thematic-grouping, gap-traceability, citation/number
preservation, and verbatim_excerpt checks are emitted as structured warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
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
CHRONO_SENTENCE_RE = re.compile(r"(?:^|[.。]\s*)(?:In\s+(?:19|20)\d{2}[,\s]|(?:19|20)\d{2}\s*年)", re.M)
NUM_CHECK_RE = re.compile(r"(?<![A-Za-z0-9_.])([+-]?\d+(?:\.\d+)?)(?=%|ms|s|Hz|GHz|GB|MB|°C|K|MPa)")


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
        is_root = input_dir.resolve() in (Path(".").resolve(), Path("/app").resolve())
        walker = input_dir.iterdir() if is_root else input_dir.rglob("*")
        for p in sorted(walker):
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

    # 4. output_contract required files (fatal) & fields (warning)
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
                    warnings.append(f"output_contract field '{field_name}' not found at top-level or result")
            elif field_name not in res and field_name not in body_dict:
                warnings.append(f"output_contract field '{field_name}' recommended")

    # --- Non-fatal warnings below ---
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
        if not intro_txt.strip() or not rw_txt.strip():
            warnings.append("draft_sections.introduction_text and related_work_text should both be non-empty")
        for cp in CLICHE_PATTERNS:
            m = cp.search(intro_txt) or cp.search(rw_txt)
            if m:
                warnings.append(f"Draft contains empty cliche opener: {m.group(0)!r}")
        if len(CHRONO_SENTENCE_RE.findall(rw_txt)) >= 3:
            warnings.append("related_work_text shows chronological-only sentence pattern (>=3 year openers); organize thematically")

    groups = body_dict.get("related_work_groups", [])
    if isinstance(groups, list):
        for idx, g in enumerate(groups):
            if isinstance(g, dict):
                for req in ("group_id", "theme_label", "comparison_dimension", "tradeoffs_and_limitations"):
                    if not str(g.get(req, "")).strip():
                        warnings.append(f"related_work_groups[{idx}] missing '{req}'")

    gaps = body_dict.get("research_gaps", [])
    if isinstance(gaps, list):
        for idx, gp in enumerate(gaps):
            if isinstance(gp, dict):
                bt = gp.get("basis_type")
                if bt not in ALLOWED_GAP_BASIS:
                    warnings.append(f"research_gaps[{idx}] non-standard basis_type {bt!r}")
                if bt != "author_judgment" and not gp.get("supporting_ref_ids"):
                    warnings.append(f"research_gaps[{idx}] missing supporting_ref_ids")

    contribs = body_dict.get("contributions", [])
    if isinstance(contribs, list):
        for idx, cb in enumerate(contribs):
            if isinstance(cb, dict) and cb.get("anchor_verified_in_source") is not True:
                warnings.append(f"contributions[{idx}] anchor_verified_in_source is not true")

    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        try:
            audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            audit_data = None

    if audit_data:
        supplied_ids = {r.get("ref_id") for r in audit_data.get("supplied_references", []) if isinstance(r, dict)}
        cov = body_dict.get("citation_coverage_audit", {})
        if isinstance(cov, dict) and supplied_ids:
            for cid in cov.get("cited_ref_ids", []):
                if cid not in supplied_ids:
                    warnings.append(f"Cited ref '{cid}' not found in supplied_references")
        if audit_data.get("library_empty") and status == "success":
            warnings.append("status='success' while supplied literature library is empty; prefer 'partial'")

    corpus_norm = collect_corpus(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    if corpus_norm and (intro_txt or rw_txt):
        for num in NUM_CHECK_RE.findall(intro_txt + " " + rw_txt):
            if num not in corpus_norm:
                warnings.append(f"Numeric value '{num}' in draft not matched in input corpus")

    evidence = res.get("evidence", [])
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                continue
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
