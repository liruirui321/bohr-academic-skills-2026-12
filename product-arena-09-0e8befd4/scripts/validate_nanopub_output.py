#!/usr/bin/env python3
"""
12-point deterministic validator for product-arena-09-0e8befd4 (Reading 14: Nanopublication).
Checks case_id, output_contract, atomicity granularity lint, 4-part Nanopub structure,
controlled predicates, minimal verbatim evidence grounding, pubinfo chain, and zero placeholders.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "unreadable", "cannot_determine", "failed"}
ALLOWED_PREDICATES = {
    "RO:causes", "RO:0002410", "SIO:associated_with", "SIO:001403",
    "STATO:outperforms", "IAO:measured_in", "OBI:uses", "NCIT:inhibits",
    "SIO:contradicts", "DCTERMS:references",
}
ALLOWED_EV_TYPES = {"direct_evidence", "indirect_inference", "cited_prior_work", "unverified"}
COMPOUND_LEAK_RE = re.compile(r";\s*[A-Za-z].{20,}|,\s*(?:whereas|while)\s+[A-Z].{20,}", re.I)
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def validate(case_json_path: Path, source_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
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
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing or empty file: {spec['value']}")
                elif fname not in res and fname not in res.get("result", {}):
                    errors.append(f"output_contract missing required field: {fname}")

    # 2. Top-level fields & status
    for rk in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if rk not in res:
            errors.append(f"Missing top-level field '{rk}'")
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be non-empty")

    # 3. Placeholder check
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    # 4. Load source index
    src_has_pdf: dict[str, bool] = {}
    src_corpus: dict[str, str] = {}
    encrypted_sources: list[str] = []
    if source_json_path and source_json_path.exists():
        sdata = json.loads(source_json_path.read_text(encoding="utf-8"))
        for s in sdata.get("sources", []):
            meta = s["metadata"]
            sid = meta["source_id"]
            src_has_pdf[sid] = bool(meta.get("has_pdf_pages", False))
            src_corpus[sid] = norm_cmp(" ".join(p.get("text", "") for p in s.get("paragraphs", [])))
            if meta.get("encrypted"):
                encrypted_sources.append(sid)

    if encrypted_sources and status == "success":
        errors.append(f"Encrypted source {encrypted_sources} cannot yield status='success'")

    result_obj = res.get("result", {})
    if not isinstance(result_obj, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    nanopubs = result_obj.get("nanopublications", [])
    if status in ("success", "partial") and not nanopubs:
        errors.append("nanopublications cannot be empty when status is success/partial")

    seen_ids: set[str] = set()
    for idx, np_item in enumerate(nanopubs):
        for part in ("head", "assertion", "provenance", "pubinfo"):
            if not isinstance(np_item.get(part), dict):
                errors.append(f"nanopublications[{idx}] missing '{part}' object")
        head = np_item.get("head", {})
        asrt = np_item.get("assertion", {})
        prov = np_item.get("provenance", {})
        pub = np_item.get("pubinfo", {})

        np_id = str(head.get("np_id", ""))
        if not np_id or np_id in seen_ids:
            errors.append(f"nanopublications[{idx}] missing or duplicate np_id {np_id!r}")
        seen_ids.add(np_id)

        # Atomicity check
        stmt = str(asrt.get("statement", ""))
        if len(stmt) > 360:
            errors.append(f"{np_id}: assertion.statement exceeds 360 chars (not atomic)")
        if COMPOUND_LEAK_RE.search(stmt):
            errors.append(f"{np_id}: assertion.statement appears to pack multiple compound clauses; split into atomic nanopubs")

        pred_curie = str((asrt.get("predicate") or {}).get("curie", ""))
        if pred_curie not in ALLOWED_PREDICATES:
            errors.append(f"{np_id}: invalid controlled predicate curie {pred_curie!r}")

        # Provenance check
        ev_type = prov.get("evidence_type")
        if ev_type not in ALLOWED_EV_TYPES:
            errors.append(f"{np_id}: invalid evidence_type {ev_type!r}")
        sid = str(prov.get("source_id", ""))
        pid = str(prov.get("paragraph_id", ""))
        span = str(prov.get("minimal_evidence_span", ""))
        pg = prov.get("page")
        if not sid or not pid or not span.strip():
            errors.append(f"{np_id}: provenance missing source_id, paragraph_id, or minimal_evidence_span")
        elif src_corpus:
            if sid not in src_corpus:
                errors.append(f"{np_id}: unknown source_id {sid!r}")
            else:
                if not src_has_pdf.get(sid, False) and pg is not None:
                    errors.append(f"{np_id}: fabricated page={pg!r} for non-PDF source {sid!r}")
                sp_n = norm_cmp(span)
                if len(sp_n) >= 8 and sp_n not in src_corpus[sid]:
                    errors.append(f"{np_id}: minimal_evidence_span not found in {sid!r}: {span[:60]!r}")

        # Pubinfo check
        for pk in ("title", "authors", "year", "doi", "version"):
            if pk not in pub:
                errors.append(f"{np_id}: pubinfo missing '{pk}'")

    # JSON-LD file check
    jsonld_path = result_obj.get("jsonld_path")
    if jsonld_path and not (out_dir / str(jsonld_path)).exists():
        errors.append(f"Declared jsonld_path missing: {jsonld_path}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Reading 14 Nanopublication output.")
    parser.add_argument("--case-json", type=Path, required=True)
    parser.add_argument("--source-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    report = validate(args.case_json, args.source_json, args.out_dir)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
