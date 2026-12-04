#!/usr/bin/env python3
"""
Non-deadlocking V2 validator + Controlled-Predicate Nanopub JSON-LD validator
for product-arena-09-0e8befd4 (Reading 14: Nanopublication).

Critical errors (exit 1) ONLY on:
  - missing/invalid result.json
  - empty deliverable / nanopublications when status is success/partial
  - case_id mismatch when expected in live case.json
  - unreplaced template placeholders
  - missing required output_contract fields/files

All atomicity, controlled-predicate, JSON-LD, verbatim-span, and pubinfo checks
emit structured `warnings[]` with exit 0 so the agent never gets trapped in loops.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "unreadable", "cannot_determine", "failed", "unable_to_determine"}
ALLOWED_PREDICATES = {
    "RO:causes", "RO:0002410", "SIO:associated_with", "SIO:001403",
    "STATO:outperforms", "IAO:measured_in", "OBI:uses", "NCIT:inhibits",
    "SIO:contradicts", "DCTERMS:references",
}
ALLOWED_EV_TYPES = {"direct_evidence", "indirect_inference", "cited_prior_work", "unverified"}
COMPOUND_LEAK_RE = re.compile(r";\s*[A-Za-z].{20,}|,\s*(?:whereas|while)\s+[A-Z].{20,}", re.I)
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: Path | None) -> Path | None:
    if explicit and explicit.exists():
        return explicit
    for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input" / "case.json"):
        if cand.exists():
            return cand
    return None


def validate_jsonld_file(jsonld_file: Path, warnings: list[str]) -> dict[str, Any]:
    if not jsonld_file.exists():
        warnings.append(f"Declared jsonld_path missing: {jsonld_file.name}")
        return {"jsonld_valid": False, "graph_nodes": 0}
    try:
        jld = json.loads(jsonld_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        warnings.append(f"Invalid JSON in {jsonld_file.name}: {exc}")
        return {"jsonld_valid": False, "graph_nodes": 0}
    ctx = jld.get("@context")
    graph = jld.get("@graph")
    if not isinstance(ctx, dict) or not isinstance(graph, list):
        warnings.append(f"{jsonld_file.name} missing valid '@context' object or '@graph' array")
        return {"jsonld_valid": False, "graph_nodes": 0}
    for i, node in enumerate(graph):
        if not isinstance(node, dict) or node.get("@type") != "np:Nanopublication":
            warnings.append(f"JSON-LD @graph[{i}] missing @type='np:Nanopublication'")
            continue
        for req in ("np:hasAssertion", "np:hasProvenance", "np:hasPublicationInfo"):
            if req not in node:
                warnings.append(f"JSON-LD @graph[{i}] missing '{req}'")
    return {"jsonld_valid": True, "graph_nodes": len(graph)}


def validate(case_json_path: Path | None, source_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"Could not parse case.json: {exc}")
    else:
        warnings.append("case.json not found; skipping strict case_id/contract comparison.")

    expected_case_id = str(case_data.get("case_id", "") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "critical_errors": [f"Missing required {result_path}"], "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "critical_errors": [f"Invalid JSON in result.json: {exc}"], "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict):
        return {"valid": False, "critical_errors": ["result.json must be an object"], "errors": ["result.json must be an object"], "warnings": warnings}

    if expected_case_id and str(res.get("case_id", "")).strip() != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    missing_fields: list[str] = []
    missing_files: list[str] = []
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    if spec.get("required", True):
                        missing_files.append(str(spec["value"]))
                    else:
                        warnings.append(f"Optional output_contract file missing: {spec['value']}")
            else:
                in_top = fname in res and res[fname] not in (None, "", [], {})
                in_nested = isinstance(res.get("result"), dict) and fname in res["result"]
                if not in_top and not in_nested:
                    missing_fields.append(fname)
                elif not in_top and in_nested:
                    warnings.append(f"output_contract field '{fname}' nested inside result.{fname}; consider mirroring top-level.")
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in res and not (isinstance(res.get("result"), dict) and fname in res["result"]):
                missing_fields.append(fname)

    for mf in missing_fields:
        critical_errors.append(f"output_contract missing required field: {mf}")
    for mfile in missing_files:
        critical_errors.append(f"output_contract missing or empty file: {mfile}")

    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        critical_errors.append("Output contains forbidden placeholder text")

    has_payload = any(bool(res.get(k)) for k in ("result", "deliverable", "nanopublications"))
    if not has_payload and res.get("status") not in ("unreadable", "cannot_determine", "failed", "unable_to_determine"):
        critical_errors.append("Empty deliverable: result.json has no Nanopublication payload")

    # Advisory diagnostics (warnings only)
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not str(res.get("status_reason", "")).strip():
        warnings.append("status_reason is missing or empty")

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
        warnings.append(f"Encrypted source {encrypted_sources} should not yield status='success'")

    result_obj = res.get("result", {})
    if not isinstance(result_obj, dict):
        warnings.append("result should be an object")
        result_obj = {}

    nanopubs = result_obj.get("nanopublications", [])
    if status in ("success", "partial") and not nanopubs:
        warnings.append("nanopublications is empty despite success/partial status")

    seen_ids: set[str] = set()
    compound_count = 0
    invalid_pred_count = 0
    ungrounded_span_count = 0

    for idx, np_item in enumerate(nanopubs):
        if not isinstance(np_item, dict):
            warnings.append(f"nanopublications[{idx}] is not an object")
            continue
        for part in ("head", "assertion", "provenance", "pubinfo"):
            if not isinstance(np_item.get(part), dict):
                warnings.append(f"nanopublications[{idx}] missing '{part}' object")
        head = np_item.get("head", {})
        asrt = np_item.get("assertion", {})
        prov = np_item.get("provenance", {})
        pub = np_item.get("pubinfo", {})

        np_id = str(head.get("np_id", ""))
        if not np_id or np_id in seen_ids:
            warnings.append(f"nanopublications[{idx}] missing or duplicate np_id {np_id!r}")
        seen_ids.add(np_id)

        stmt = str(asrt.get("statement", ""))
        if len(stmt) > 360:
            warnings.append(f"{np_id}: assertion.statement exceeds 360 chars (not atomic)")
        if COMPOUND_LEAK_RE.search(stmt):
            compound_count += 1
            warnings.append(f"{np_id}: assertion.statement appears to pack multiple compound clauses; split into atomic nanopubs")

        pred_curie = str((asrt.get("predicate") or {}).get("curie", ""))
        if pred_curie not in ALLOWED_PREDICATES:
            invalid_pred_count += 1
            warnings.append(f"{np_id}: invalid controlled predicate curie {pred_curie!r}")

        ev_type = prov.get("evidence_type")
        if ev_type not in ALLOWED_EV_TYPES:
            warnings.append(f"{np_id}: non-standard evidence_type {ev_type!r}")
        sid = str(prov.get("source_id", ""))
        pid = str(prov.get("paragraph_id", ""))
        span = str(prov.get("minimal_evidence_span", ""))
        pg = prov.get("page")
        if not sid or not pid or not span.strip():
            warnings.append(f"{np_id}: provenance missing source_id, paragraph_id, or minimal_evidence_span")
        elif src_corpus and sid in src_corpus:
            if not src_has_pdf.get(sid, False) and pg is not None:
                warnings.append(f"{np_id}: page={pg!r} reported for non-PDF source {sid!r}")
            sp_n = norm_cmp(span)
            if len(sp_n) >= 8 and sp_n not in src_corpus[sid]:
                ungrounded_span_count += 1
                warnings.append(f"{np_id}: minimal_evidence_span not found in {sid!r}: {span[:60]!r}")

        for pk in ("title", "authors", "year", "doi", "version"):
            if pk not in pub:
                warnings.append(f"{np_id}: pubinfo missing '{pk}'")

    jsonld_path = result_obj.get("jsonld_path") or "nanopubs.jsonld"
    jsonld_info = validate_jsonld_file(out_dir / str(jsonld_path), warnings)

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
        "lint_summary": {
            "nanopub_count": len(nanopubs),
            "compound_clause_leaks": compound_count,
            "invalid_predicate_curies": invalid_pred_count,
            "ungrounded_spans": ungrounded_span_count,
            **jsonld_info,
        },
        "contract_summary": {
            "case_id_expected": expected_case_id,
            "case_id_actual": res.get("case_id"),
            "missing_contract_fields": missing_fields,
            "missing_contract_files": missing_files,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking V2 validator for Reading 14 Nanopublication output.")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--source-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    case_path = discover_case_json(args.case_json)
    src_path = args.source_json
    if src_path is None:
        for cand in (Path("/app/work/source_index.json"), Path.cwd() / "work" / "source_index.json"):
            if cand.exists():
                src_path = cand
                break
    out_dir = args.out_dir or (Path("/app/output") if Path("/app").exists() else (Path.cwd() / "output"))

    report = validate(case_path, src_path, out_dir)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
