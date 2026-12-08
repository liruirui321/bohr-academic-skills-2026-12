#!/usr/bin/env python3
"""
Non-deadlocking deterministic validator for product-arena-03-429cc14d
(Citation & Reference Management).

Fatal errors (exit 1) ONLY on:
  1. Missing or invalid JSON in result.json
  2. Wrong case_id when case.json provides a non-empty case_id
  3. Empty deliverable / empty result payload or invalid status enum
  4. Missing or empty file explicitly required by output_contract
  5. Forbidden placeholder stubs (TODO/TBD/FIXME/lorem ipsum/placeholder)
  6. False live remote database verification claims in offline evaluation

All arithmetic conservation, merge-reason, sequential 1..N numbering, claim-link,
excerpt-grounding, and uncertainty checks emit structured advisory warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_SUPPORT = {"supported", "weak_or_partial", "mismatch", "missing_fulltext", "fabricated_or_unverified"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_ONLINE_RE = re.compile(
    r"(?:verified live via crossref api|checked online pubmed database|live cnki lookup confirmed)",
    re.I,
)
NUMERIC_MARKER_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")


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
            if p.is_file() and p.suffix.lower() in (".json", ".bib", ".ris", ".enw", ".txt", ".md", ".tex", ".csv", ".tsv"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def expand_nums(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b and b - a <= 100:
                out.extend(range(a, b + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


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

    # 1. Fatal: case_id match
    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. Fatal: status & empty deliverable
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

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

    # 3. Fatal: output_contract required files; advisory for fields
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
                    warnings.append(f"output_contract field '{field_name}' missing")
            elif field_name not in res and field_name not in body_dict:
                warnings.append(f"output_contract field '{field_name}' recommended")

    # 4. Fatal: placeholder stubs & fabricated live online verification claims
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")
    if FALSE_ONLINE_RE.search(raw_dump):
        errors.append("Output claims live remote database verification in offline evaluation")

    # --- Advisory checks below (warnings only, exit 0) ---
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            warnings.append(f"Missing recommended top-level field '{req_key}'")

    for rk in (
        "library_summary",
        "deduplication_log",
        "numbering_sync_map",
        "claim_citation_links",
        "formatted_bibliography",
        "updated_manuscript_text",
        "anomalies_and_fabricated_checks",
    ):
        if body_dict and rk not in body_dict:
            warnings.append(f"result missing recommended field '{rk}'")

    lib = body_dict.get("library_summary", {})
    if isinstance(lib, dict) and lib:
        if all(isinstance(lib.get(k), int) for k in ("raw_entry_count", "merged_duplicate_count", "canonical_entry_count")):
            if lib["raw_entry_count"] - lib["merged_duplicate_count"] != lib["canonical_entry_count"]:
                warnings.append("Library arithmetic mismatch: raw_entry_count - merged_duplicate_count != canonical_entry_count")
        if all(isinstance(lib.get(k), int) for k in ("cited_count", "uncited_count", "canonical_entry_count")):
            if lib["cited_count"] + lib["uncited_count"] != lib["canonical_entry_count"]:
                warnings.append("Library arithmetic mismatch: cited_count + uncited_count != canonical_entry_count")

    dedup = body_dict.get("deduplication_log", [])
    if isinstance(dedup, list) and isinstance(lib.get("merged_duplicate_count"), int):
        merged_total = sum(len(d.get("merged_from_ids", [])) for d in dedup if isinstance(d, dict))
        if merged_total != lib["merged_duplicate_count"]:
            warnings.append(f"deduplication_log merged count ({merged_total}) != merged_duplicate_count ({lib['merged_duplicate_count']})")
        for idx, d in enumerate(dedup):
            if not isinstance(d, dict) or not str(d.get("merge_reason", "")).strip() or not d.get("kept_id"):
                warnings.append(f"deduplication_log[{idx}] missing kept_id or merge_reason")

    ms_text = str(body_dict.get("updated_manuscript_text", ""))
    bib = body_dict.get("formatted_bibliography", [])
    bib_nums = {b.get("number") for b in bib if isinstance(b, dict) and isinstance(b.get("number"), int)}
    if isinstance(bib, list) and isinstance(lib.get("canonical_entry_count"), int):
        if len(bib) != lib["canonical_entry_count"]:
            warnings.append(f"formatted_bibliography length ({len(bib)}) != canonical_entry_count ({lib['canonical_entry_count']})")

    in_text_nums: list[int] = []
    for m in NUMERIC_MARKER_RE.finditer(ms_text):
        in_text_nums.extend(expand_nums(m.group(1)))
    if in_text_nums:
        seen_order: list[int] = []
        for n in in_text_nums:
            if bib_nums and n not in bib_nums:
                warnings.append(f"In-text citation [{n}] has no matching entry in formatted_bibliography")
            if n not in seen_order:
                seen_order.append(n)
        expected_seq = list(range(1, len(seen_order) + 1))
        if seen_order != expected_seq:
            warnings.append(f"Numeric citations not sequential 1..N in first-appearance order: got {seen_order}, expected {expected_seq}")

    claims = body_dict.get("claim_citation_links", [])
    if isinstance(claims, list):
        for idx, cl in enumerate(claims):
            if not isinstance(cl, dict):
                warnings.append(f"claim_citation_links[{idx}] must be an object")
                continue
            if cl.get("support_status") not in ALLOWED_SUPPORT:
                warnings.append(f"claim_citation_links[{idx}] non-standard support_status {cl.get('support_status')!r}")
            for req in ("claim_id", "claim_text", "evidence_basis"):
                if not str(cl.get(req, "")).strip():
                    warnings.append(f"claim_citation_links[{idx}] missing '{req}'")

    audit_data: dict[str, Any] | None = None
    if audit_json_path and audit_json_path.exists():
        try:
            audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            audit_data = None
        if audit_data:
            exp_raw = audit_data.get("library_summary", {}).get("raw_entry_count")
            if isinstance(exp_raw, int) and isinstance(lib.get("raw_entry_count"), int) and lib["raw_entry_count"] != exp_raw:
                warnings.append(f"raw_entry_count ({lib['raw_entry_count']}) diverges from audited library ({exp_raw})")

    corpus_norm = collect_corpus(input_dir or (case_json_path.parent if case_json_path else None), audit_data)
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        warnings.append("evidence is empty when status is 'success' or 'partial'")
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                warnings.append(f"evidence[{idx}] must be an object")
                continue
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{idx}] verbatim_excerpt not verbatim-matched in local corpus")

    has_bad_claim = any(
        isinstance(c, dict) and c.get("support_status") in ("mismatch", "missing_fulltext", "fabricated_or_unverified")
        for c in (claims if isinstance(claims, list) else [])
    )
    dangling_c = lib.get("dangling_citation_count", 0) if isinstance(lib, dict) else 0
    unc = res.get("uncertainties", [])
    if (dangling_c > 0 or has_bad_claim) and status == "success" and (not isinstance(unc, list) or len(unc) == 0):
        warnings.append("status='success' with empty uncertainties while dangling citations or unsupported claims exist")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate citation & reference result.json.")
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
