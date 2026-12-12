#!/usr/bin/env python3
"""
Non-deadlocking 10-point validator for product-arena-03-429cc14d.

Fatal errors (exit 1) ONLY on: missing/invalid/empty result.json, wrong case_id,
empty deliverable, missing/empty required output_contract path, placeholder stubs,
or fabricated remote database API claims. All arithmetic, numbering, schema,
claim-status, and excerpt-grounding checks emit structured warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS = str(Path(__file__).resolve().parent)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from manage_citations import (  # noqa: E402
    _is_hidden,
    _load_json_dict,
    discover_case_json,
)

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_SUPPORT = {"supported", "weak_or_partial", "mismatch", "missing_fulltext", "fabricated_or_unverified"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FALSE_ONLINE_RE = re.compile(
    r"(?<!no\s)(?<!not\s)(?<!without\s)(?<!never\s)"
    r"(?:verified\s+(?:live\s+)?(?:via|through|using)\s+(?:live\s+)?(?:crossref|pubmed|cnki|doi(?:\.org)?|openalex|semantic\s+scholar)\b"
    r"|live\s+(?:crossref|pubmed|cnki|doi)(?:/(?:crossref|pubmed|cnki|doi))*\s*(?:api|lookup|check|verification|query)?\b"
    r"|checked\s+online\s+(?:pubmed|crossref|cnki|doi)\s+(?:database|api|lookup)"
    r"|(?:online|live)\s+(?:doi|crossref|pubmed|cnki)\s+(?:api\s+)?(?:lookup|check|verification)\s+confirmed)",
    re.I,
)
NUMERIC_MARKER_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[{}]", "", text or "")).strip().lower()


def discover_out_dir(explicit: str = "") -> Path:
    if explicit: return Path(explicit)
    for c in (Path("/app/output"), Path("output"), Path(".")):
        if (c / "result.json").is_file(): return c
    return Path("/app/output") if Path("/app").exists() else Path("output")


def collect_corpus(input_dir: Path | None, audit_data: dict[str, Any] | None) -> str:
    chunks = [json.dumps(audit_data, ensure_ascii=False)] if audit_data else []
    if input_dir and input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and not _is_hidden(p, input_dir) and p.suffix.lower() in (".json", ".bib", ".ris", ".enw", ".txt", ".md", ".tex", ".csv", ".tsv"):
                try: chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError: pass
    return norm_cmp(" ".join(chunks))


def expand_nums(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", part.strip())
        if m and int(m.group(1)) <= int(m.group(2)) <= int(m.group(1)) + 100: out.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.strip().isdigit(): out.append(int(part.strip()))
    return out


def validate(case_json_path: Path | None, audit_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    errors, warnings = [], []
    case_data, case_err = _load_json_dict(case_json_path)
    if case_err: warnings.append(f"{case_err}; skipping case_id/contract check")
    elif not case_json_path or not case_json_path.is_file(): warnings.append("case.json not found; running schema-flexible validation")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract, result_path = case_data.get("output_contract", {}), out_dir / "result.json"
    if not result_path.is_file(): return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}
    res, res_err = _load_json_dict(result_path)
    if res_err or not res: return {"valid": False, "errors": [res_err or "result.json must be a non-empty JSON object"], "warnings": warnings}

    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump): errors.append("Output contains forbidden placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")
    if FALSE_ONLINE_RE.search(raw_dump): errors.append("Output claims live remote database verification in offline evaluation")

    body, deliv = res.get("result"), res.get("deliverable")
    has_other = any(bool(v) for k, v in res.items() if k not in ("case_id", "status", "status_reason", "uncertainties", "evidence", "result", "deliverable"))
    if not (isinstance(body, (dict, list, str)) and body) and not (isinstance(deliv, (dict, list, str)) and deliv) and not has_other:
        errors.append("Empty deliverable: result.json has no substantive 'result' or 'deliverable' payload")

    body_dict = body if isinstance(body, dict) else {}
    if isinstance(contract, dict):
        for fn, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.is_file() or tf.stat().st_size == 0: errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif fn not in res and fn not in body_dict: warnings.append(f"output_contract field '{fn}' recommended")

    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res: warnings.append(f"Missing recommended top-level field '{req_key}'")
    status = res.get("status")
    if status is not None and status not in ALLOWED_STATUS: warnings.append(f"Non-standard status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not str(res.get("status_reason") or "").strip(): warnings.append("status_reason should be a non-empty string")
    for rk in ("library_summary", "deduplication_log", "numbering_sync_map", "claim_citation_links", "formatted_bibliography", "updated_manuscript_text", "anomalies_and_fabricated_checks"):
        if body_dict and rk not in body_dict: warnings.append(f"result missing recommended field '{rk}'")

    lib = body_dict.get("library_summary", {})
    if isinstance(lib, dict) and lib:
        if all(isinstance(lib.get(k), int) for k in ("raw_entry_count", "merged_duplicate_count", "canonical_entry_count")):
            if lib["raw_entry_count"] - lib["merged_duplicate_count"] != lib["canonical_entry_count"]:
                warnings.append("Library arithmetic mismatch: raw - merged != canonical")
        if all(isinstance(lib.get(k), int) for k in ("cited_count", "uncited_count", "canonical_entry_count")):
            if lib["cited_count"] + lib["uncited_count"] != lib["canonical_entry_count"]:
                warnings.append("Library arithmetic mismatch: cited + uncited != canonical")

    dedup = body_dict.get("deduplication_log", [])
    if isinstance(dedup, list) and isinstance(lib, dict) and isinstance(lib.get("merged_duplicate_count"), int):
        merged_total = sum(len(d.get("merged_from_ids", [])) for d in dedup if isinstance(d, dict))
        if merged_total != lib["merged_duplicate_count"]:
            warnings.append(f"deduplication_log count ({merged_total}) != merged_duplicate_count ({lib['merged_duplicate_count']})")
        for idx, d in enumerate(dedup):
            if not isinstance(d, dict) or not str(d.get("merge_reason", "")).strip() or not d.get("kept_id"):
                warnings.append(f"deduplication_log[{idx}] missing kept_id or merge_reason")

    ms_text = str(body_dict.get("updated_manuscript_text", ""))
    bib = body_dict.get("formatted_bibliography", [])
    bib_nums = {b.get("number") for b in bib if isinstance(b, dict) and isinstance(b.get("number"), int)}
    ms_clean = re.sub(r"\[UNRESOLVED:(?:\[[^\]]*\]|[^\]])*\]", "", ms_text)
    in_text_nums = [n for m in NUMERIC_MARKER_RE.finditer(ms_clean) for n in expand_nums(m.group(1)) if 1 <= n <= 1900]
    if in_text_nums:
        seen_order: list[int] = []
        for n in in_text_nums:
            if bib_nums and n not in bib_nums:
                warnings.append(f"In-text citation [{n}] has no matching entry in formatted_bibliography")
            if n not in seen_order:
                seen_order.append(n)
        if seen_order != list(range(1, len(seen_order) + 1)):
            warnings.append(f"Numeric citations not sequential 1..N in first-appearance order: {seen_order}")

    claims = body_dict.get("claim_citation_links", [])
    if isinstance(claims, list):
        for idx, cl in enumerate(claims):
            if isinstance(cl, dict):
                if cl.get("support_status") not in ALLOWED_SUPPORT:
                    warnings.append(f"claim_citation_links[{idx}] non-standard support_status {cl.get('support_status')!r}")
                for req in ("claim_id", "claim_text", "evidence_basis"):
                    if not str(cl.get(req, "")).strip():
                        warnings.append(f"claim_citation_links[{idx}] missing '{req}'")

    audit_data, _ = _load_json_dict(audit_json_path)
    if audit_data and isinstance(lib, dict):
        exp_raw = audit_data.get("library_summary", {}).get("raw_entry_count")
        if isinstance(exp_raw, int) and isinstance(lib.get("raw_entry_count"), int) and lib["raw_entry_count"] != exp_raw:
            warnings.append(f"raw_entry_count ({lib['raw_entry_count']}) diverges from audited library ({exp_raw})")

    corpus_norm = collect_corpus(input_dir or (case_json_path.parent if case_json_path else None), audit_data or None)
    for idx, ev in enumerate(res.get("evidence") if isinstance(res.get("evidence"), list) else []):
        if isinstance(ev, dict) and str(ev.get("verbatim_excerpt", "")).strip() and corpus_norm and norm_cmp(str(ev["verbatim_excerpt"])) not in corpus_norm:
            warnings.append(f"evidence[{idx}] verbatim_excerpt not matched in local corpus")

    has_bad_claim = any(isinstance(c, dict) and c.get("support_status") in ("mismatch", "fabricated_or_unverified") for c in (claims if isinstance(claims, list) else []))
    dangling_c = lib.get("dangling_citation_count", 0) if isinstance(lib, dict) else 0
    if (dangling_c > 0 or has_bad_claim) and status == "success" and not res.get("uncertainties"):
        warnings.append("status='success' with empty uncertainties while dangling or mismatched claims exist")

    return {"valid": not errors, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate citation & reference result.json.")
    for flg in ("--case-json", "--audit-json", "--out-dir", "--input-dir", "--out"): ap.add_argument(flg, default="")
    args = ap.parse_args()
    in_dir = Path(args.input_dir) if args.input_dir and Path(args.input_dir).is_dir() else None
    case_path, out_dir = discover_case_json(args.case_json, in_dir), discover_out_dir(args.out_dir)
    audit_path = Path(args.audit_json) if args.audit_json else next((c for c in (Path("/app/work/citation_audit.json"), Path("work/citation_audit.json")) if c.is_file()), None)
    rep = validate(case_path, audit_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True); Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__": raise SystemExit(main())
