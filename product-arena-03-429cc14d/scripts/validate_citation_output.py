#!/usr/bin/env python3
"""10-point deterministic validator for product-arena-03-429cc14d."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_SUPPORT = {"supported", "weak_or_partial", "mismatch", "missing_fulltext", "fabricated_or_unverified"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_ONLINE_RE = re.compile(r"(?:verified live via crossref api|checked online pubmed database|live cnki lookup confirmed)", re.I)
NUMERIC_MARKER_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[{}]", "", text or "")).strip().lower()


def discover_case_json(explicit: str = "", input_dir: Path | None = None) -> Path | None:
    cands = [Path(explicit)] if explicit else []
    if input_dir and input_dir.exists():
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("materials/case.json"), Path("case.json")])
    return next((c for c in cands if c.exists() and c.is_file()), None)


def discover_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    for c in (Path("/app/output"), Path("output"), Path(".")):
        if (c / "result.json").exists():
            return c
    return Path("/app/output") if Path("/app").exists() else Path("output")


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks = [json.dumps(audit_data, ensure_ascii=False)] if audit_data else []
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".bib", ".ris", ".txt", ".md", ".tex", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def expand_nums(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part.strip())
        if m and int(m.group(1)) <= int(m.group(2)) <= int(m.group(1)) + 100:
            out.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.strip().isdigit():
            out.append(int(part.strip()))
    return out


def validate(case_json_path: Path, audit_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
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

    # 1. case_id & 2. output_contract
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

    # 3. Top-level keys & status + 4. Placeholders / false online claims
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")
    if FALSE_ONLINE_RE.search(raw_dump):
        errors.append("Output claims live remote database verification in offline evaluation")

    # 5. Library arithmetic conservation & 6. Dedup log completeness
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}
    for rk in ("library_summary", "deduplication_log", "numbering_sync_map", "claim_citation_links", "formatted_bibliography", "updated_manuscript_text", "anomalies_and_fabricated_checks"):
        if rk not in body:
            errors.append(f"result missing required field '{rk}'")

    lib = body.get("library_summary", {})
    if isinstance(lib, dict):
        for k in ("raw_entry_count", "merged_duplicate_count", "canonical_entry_count", "cited_count", "uncited_count", "dangling_citation_count"):
            if not isinstance(lib.get(k), int) or lib[k] < 0:
                errors.append(f"library_summary.{k} must be a non-negative integer")
        if all(isinstance(lib.get(k), int) for k in ("raw_entry_count", "merged_duplicate_count", "canonical_entry_count")):
            if lib["raw_entry_count"] - lib["merged_duplicate_count"] != lib["canonical_entry_count"]:
                errors.append("Library arithmetic mismatch: raw_entry_count - merged_duplicate_count != canonical_entry_count")
        if all(isinstance(lib.get(k), int) for k in ("cited_count", "uncited_count", "canonical_entry_count")):
            if lib["cited_count"] + lib["uncited_count"] != lib["canonical_entry_count"]:
                errors.append("Library arithmetic mismatch: cited_count + uncited_count != canonical_entry_count")

    dedup = body.get("deduplication_log", [])
    if isinstance(dedup, list) and isinstance(lib.get("merged_duplicate_count"), int):
        merged_total = sum(len(d.get("merged_from_ids", [])) for d in dedup if isinstance(d, dict))
        if merged_total != lib["merged_duplicate_count"]:
            errors.append(f"deduplication_log merged ID count ({merged_total}) != merged_duplicate_count ({lib['merged_duplicate_count']})")
        for idx, d in enumerate(dedup):
            if not isinstance(d, dict) or not str(d.get("merge_reason", "")).strip() or not d.get("kept_id"):
                errors.append(f"deduplication_log[{idx}] missing kept_id or merge_reason")

    # 7. Bidirectional sync & 1..N sequential continuity
    ms_text = str(body.get("updated_manuscript_text", ""))
    bib = body.get("formatted_bibliography", [])
    bib_nums = {b.get("number") for b in bib if isinstance(b, dict) and isinstance(b.get("number"), int)}
    if isinstance(bib, list) and isinstance(lib.get("canonical_entry_count"), int) and len(bib) != lib["canonical_entry_count"]:
        errors.append(f"formatted_bibliography length ({len(bib)}) != canonical_entry_count ({lib['canonical_entry_count']})")

    ms_clean = re.sub(r"\[UNRESOLVED:(?:\[[^\]]*\]|[^\]])*\]", "", ms_text)
    in_text_nums = [n for m in NUMERIC_MARKER_RE.finditer(ms_clean) for n in expand_nums(m.group(1))]
    if in_text_nums:
        seen_order: list[int] = []
        for n in in_text_nums:
            if n not in bib_nums:
                errors.append(f"In-text citation [{n}] has no matching entry in formatted_bibliography")
            if n not in seen_order:
                seen_order.append(n)
        if seen_order != list(range(1, len(seen_order) + 1)):
            errors.append(f"Numeric citations in updated_manuscript_text are not sequential 1..N in first-appearance order: got {seen_order}")

    # 8. Claim-level links & audit cross-check
    claims = body.get("claim_citation_links", [])
    if isinstance(claims, list):
        for idx, cl in enumerate(claims):
            if not isinstance(cl, dict):
                errors.append(f"claim_citation_links[{idx}] must be an object")
                continue
            if cl.get("support_status") not in ALLOWED_SUPPORT:
                errors.append(f"claim_citation_links[{idx}] invalid support_status {cl.get('support_status')!r}")
            for req in ("claim_id", "claim_text", "evidence_basis"):
                if not str(cl.get(req, "")).strip():
                    errors.append(f"claim_citation_links[{idx}] missing non-empty '{req}'")

    audit_data = json.loads(audit_json_path.read_text(encoding="utf-8")) if (audit_json_path and audit_json_path.exists()) else None
    if audit_data:
        exp_raw = audit_data.get("library_summary", {}).get("raw_entry_count")
        if isinstance(exp_raw, int) and isinstance(lib.get("raw_entry_count"), int) and lib["raw_entry_count"] != exp_raw:
            errors.append(f"raw_entry_count ({lib['raw_entry_count']}) diverges from audited library ({exp_raw})")

    # 9. Evidence grounding & 10. Uncertainty honesty
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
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

    has_bad_claim = any(isinstance(c, dict) and c.get("support_status") in ("mismatch", "missing_fulltext", "fabricated_or_unverified") for c in (claims if isinstance(claims, list) else []))
    dangling_c = lib.get("dangling_citation_count", 0) if isinstance(lib, dict) else 0
    unc = res.get("uncertainties", [])
    if (dangling_c > 0 or has_bad_claim) and status == "success" and (not isinstance(unc, list) or not unc):
        errors.append("status cannot be 'success' with empty uncertainties when dangling citations or unsupported/mismatched claims exist")

    return {"valid": not errors, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate citation & reference result.json.")
    ap.add_argument("--case-json", default="")
    ap.add_argument("--audit-json", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--input-dir", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir and Path(args.input_dir).exists() else None
    case_path = discover_case_json(args.case_json, in_dir)
    if case_path is None:
        print(json.dumps({"valid": False, "errors": ["Missing case.json in explicit or default paths"], "warnings": []}, indent=2))
        return 1
    out_dir = discover_out_dir(args.out_dir)
    audit_path = Path(args.audit_json) if args.audit_json else next((c for c in (Path("/app/work/citation_audit.json"), Path("work/citation_audit.json")) if c.exists()), None)
    rep = validate(case_path, audit_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
