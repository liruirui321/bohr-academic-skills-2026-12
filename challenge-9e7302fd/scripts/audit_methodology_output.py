#!/usr/bin/env python3
"""
Deterministic post-generation auditor for Research Methodology & Statistical Review (challenge-9e7302fd).
Python 3.9+ stdlib-only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REQUIRED_GENERAL_FACETS = {
    "factual_verification",
    "citation_support",
    "method_design",
    "statistical_reporting",
    "argument_chain",
    "academic_norms",
}
REQUIRED_METHOD_DIMENSIONS = {
    "study_design",
    "variable_definition",
    "statistical_methods",
    "sample_size_power",
    "result_reporting",
}
VALID_CATEGORIES = {"factual_error", "insufficient_evidence", "compliance_issue", "advisory", "passed"}
VALID_GAP_TYPES = {"not_reported", "methodological_error", "reporting_contradiction", "acceptable_with_caveat", "compliant"}
VALID_SEVERITIES = {"critical", "major", "minor", "info"}
VALID_VERIFY_STATUS = {"verified_defect", "pending_review", "passed", "not_applicable"}
VALID_STATUS_CODES = {"success", "partial", "unable_to_determine", "refused", "failed"}
VAGUE_REC_RE = re.compile(
    r"^(?:建议修改|请修改|统计方法不当|建议补充样本量说明|建议补充方法学说明|建议核实|needs\s+revision|improve\s+statistics)\.?$",
    re.IGNORECASE,
)
STAT_TOKEN_RE = re.compile(
    r"(?:\b[Nn]\s*=\s*\d+(?:\.\d+)?|\bp\s*[<=>]\s*0?\.\d+|\b(?:OR|HR|RR|aOR|aHR)\s*=\s*[-+]?\d+(?:\.\d+)?|\b\d+(?:\.\d+)?\s*%)"
)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def load_source_corpus(inspection_json: Path | None, index_json: Path | None) -> tuple[dict[str, str], dict[tuple[str, int], str], dict[str, dict[str, Any]], dict[str, Any]]:
    insp: dict[str, Any] = {}
    if inspection_json and inspection_json.exists():
        insp = json.loads(inspection_json.read_text(encoding="utf-8"))
        if index_json is None:
            cand = inspection_json.parent / "source_index.json"
            if cand.exists():
                index_json = cand
    file_texts: dict[str, str] = {}
    page_texts: dict[tuple[str, int], str] = {}
    file_meta: dict[str, dict[str, Any]] = {}
    if index_json and index_json.exists():
        idx = json.loads(index_json.read_text(encoding="utf-8"))
        for fm in idx.get("files", []):
            file_meta[fm["file"]] = fm
        grouped: dict[str, list[str]] = {}
        by_page: dict[tuple[str, int], list[str]] = {}
        for ch in idx.get("chunks", []):
            grouped.setdefault(ch["file"], []).append(ch["text"])
            if ch.get("page") is not None:
                by_page.setdefault((ch["file"], int(ch["page"])), []).append(ch["text"])
        for fname, parts in grouped.items():
            file_texts[fname] = norm_ws("\n".join(parts))
        for k, parts in by_page.items():
            page_texts[k] = norm_ws("\n".join(parts))
    return file_texts, page_texts, file_meta, insp


def check_contract(case_data: dict[str, Any], result_data: dict[str, Any], out_dir: Path, errors: list[str]) -> None:
    expected_id = str(case_data.get("case_id", ""))
    actual_id = str(result_data.get("case_id", ""))
    if not actual_id or (expected_id and actual_id != expected_id):
        errors.append(f"CASE_ID_MISMATCH: expected={expected_id!r}, got={actual_id!r}")
    for key in ("case_id", "result", "evidence", "status", "uncertainties"):
        if key not in result_data:
            errors.append(f"MISSING_UNIFIED_KEY: {key}")
    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k, spec in oc.items():
            if isinstance(spec, dict) and spec.get("type") == "path":
                rel = spec.get("value") or k
                target = out_dir / str(rel)
                if spec.get("required", True) and (not target.exists() or target.stat().st_size == 0):
                    errors.append(f"MISSING_CONTRACT_FILE: {rel}")
            else:
                if k not in result_data and not (isinstance(result_data.get("result"), dict) and k in result_data["result"]):
                    errors.append(f"MISSING_CONTRACT_FIELD: {k}")


def audit_output(
    case_json: Path,
    out_dir: Path,
    inspection_json: Path | None,
    index_json: Path | None,
) -> tuple[bool, dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    case_data = json.loads(case_json.read_text(encoding="utf-8"))
    result_path = out_dir / "result.json"
    if not result_path.exists():
        return False, {"passed": False, "errors": ["MISSING_RESULT_JSON"], "warnings": []}
    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {"passed": False, "errors": [f"INVALID_RESULT_JSON: {exc}"], "warnings": []}
    if not isinstance(data, dict):
        return False, {"passed": False, "errors": ["RESULT_JSON_NOT_OBJECT"], "warnings": []}

    check_contract(case_data, data, out_dir, errors)
    file_texts, page_texts, file_meta, insp = load_source_corpus(inspection_json, index_json)
    full_corpus = norm_ws("\n".join(file_texts.values()))

    status_obj = data.get("status")
    if not isinstance(status_obj, dict) or status_obj.get("code") not in VALID_STATUS_CODES:
        errors.append("INVALID_STATUS_OBJECT")
    elif insp.get("has_incomplete_extraction") and status_obj.get("code") == "success":
        if not (data.get("uncertainties") or []):
            errors.append("DISHONEST_STATUS_ON_INCOMPLETE_INPUT")

    res_obj = data.get("result")
    if not isinstance(res_obj, dict):
        errors.append("RESULT_FIELD_NOT_OBJECT")
        res_obj = {}

    fc = res_obj.get("facet_coverage")
    if not isinstance(fc, dict):
        errors.append("MISSING_FACET_COVERAGE")
    else:
        missing_gen = sorted(REQUIRED_GENERAL_FACETS - set(fc.keys()))
        missing_dim = sorted(REQUIRED_METHOD_DIMENSIONS - set(fc.keys()))
        if missing_gen:
            errors.append(f"MISSING_REQUIRED_FACETS: {missing_gen}")
        if missing_dim:
            errors.append(f"MISSING_METHOD_DIMENSIONS: {missing_dim}")

    ev_list = data.get("evidence")
    if not isinstance(ev_list, list):
        errors.append("EVIDENCE_NOT_LIST")
        ev_list = []
    ev_ids: set[str] = set()
    for idx, ev in enumerate(ev_list):
        if not isinstance(ev, dict):
            errors.append(f"EVIDENCE_ITEM_NOT_OBJECT[{idx}]")
            continue
        eid = str(ev.get("evidence_id", ""))
        if eid:
            ev_ids.add(eid)
        excerpt = norm_ws(str(ev.get("verbatim_excerpt", "")))
        sfile = str(ev.get("source_file", ""))
        if not excerpt:
            errors.append(f"EMPTY_EVIDENCE_EXCERPT[{eid or idx}]")
        elif full_corpus:
            target_text = file_texts.get(sfile, full_corpus)
            if excerpt not in target_text and excerpt not in full_corpus:
                errors.append(f"EVIDENCE_EXCERPT_NOT_FOUND[{eid or idx}]")

    findings = res_obj.get("findings")
    if not isinstance(findings, list):
        errors.append("FINDINGS_NOT_LIST")
        findings = []

    for idx, f in enumerate(findings):
        if not isinstance(f, dict):
            errors.append(f"FINDING_NOT_OBJECT[{idx}]")
            continue
        fid = str(f.get("finding_id") or f"F{idx+1}")
        cat = f.get("category")
        gap = f.get("reporting_gap_type")
        sev = f.get("severity")
        vstat = f.get("verification_status")
        if cat not in VALID_CATEGORIES:
            errors.append(f"INVALID_CATEGORY[{fid}]: {cat!r}")
        if gap not in VALID_GAP_TYPES:
            errors.append(f"INVALID_REPORTING_GAP_TYPE[{fid}]: {gap!r}")
        if sev not in VALID_SEVERITIES:
            errors.append(f"INVALID_SEVERITY[{fid}]: {sev!r}")
        if vstat not in VALID_VERIFY_STATUS:
            errors.append(f"INVALID_VERIFICATION_STATUS[{fid}]: {vstat!r}")

        if gap == "not_reported" and cat == "factual_error":
            errors.append(f"NOT_REPORTED_MISLABELED_AS_ERROR[{fid}]: omission must use insufficient_evidence or compliance_issue, not factual_error")
        if gap in {"methodological_error", "reporting_contradiction"} and cat == "advisory":
            errors.append(f"ERROR_DOWNGRADED_TO_ADVISORY[{fid}]")
        if cat == "advisory" and sev == "critical":
            errors.append(f"ADVISORY_CANNOT_BE_CRITICAL[{fid}]")
        if not str(f.get("severity_rationale", "")).strip():
            errors.append(f"MISSING_SEVERITY_RATIONALE[{fid}]")

        rec = str(f.get("recommendation", "")).strip()
        if cat != "passed" and (len(rec) < 8 or VAGUE_REC_RE.match(rec)):
            errors.append(f"VAGUE_OR_EMPTY_RECOMMENDATION[{fid}]: {rec!r}")

        loc = f.get("location")
        sfile = ""
        if not isinstance(loc, dict) or not str(loc.get("file", "")).strip() or not str(loc.get("locator_string", "")).strip():
            errors.append(f"MISSING_LOCATION_FIELDS[{fid}]")
        else:
            sfile = str(loc.get("file", ""))
            if file_meta and sfile not in file_meta and sfile != "task.md":
                errors.append(f"UNKNOWN_SOURCE_FILE[{fid}]: {sfile!r}")
            page = loc.get("page")
            if page is not None:
                if not isinstance(page, int) or page < 1:
                    errors.append(f"INVALID_PAGE_NUMBER[{fid}]: {page!r}")
                elif sfile in file_meta and file_meta[sfile].get("max_pages") and page > file_meta[sfile]["max_pages"]:
                    errors.append(f"PAGE_OUT_OF_RANGE[{fid}]: page={page}")

        quote = norm_ws(str(f.get("source_quote", "")))
        if not quote:
            errors.append(f"EMPTY_SOURCE_QUOTE[{fid}]")
        elif full_corpus:
            target_text = file_texts.get(sfile, full_corpus)
            if quote not in target_text and quote not in full_corpus:
                errors.append(f"QUOTE_NOT_FOUND_IN_SOURCE[{fid}]: {quote[:80]!r}")
            else:
                page = loc.get("page") if isinstance(loc, dict) else None
                if isinstance(page, int) and (sfile, page) in page_texts and quote not in page_texts[(sfile, page)]:
                    errors.append(f"QUOTE_NOT_ON_DECLARED_PAGE[{fid}]: page={page}")
                for tok in STAT_TOKEN_RE.findall(quote):
                    if norm_ws(tok) not in target_text and norm_ws(tok) not in full_corpus:
                        errors.append(f"SWAPPED_METRIC[{fid}]: {tok!r}")

        if cat != "passed" and not str(f.get("judgment_basis", "")).strip():
            errors.append(f"MISSING_JUDGMENT_BASIS[{fid}]")

        for eid in (f.get("evidence_ids") or []):
            if ev_ids and eid not in ev_ids:
                errors.append(f"DANGLING_EVIDENCE_ID[{fid}]: {eid!r}")

    if insp.get("math_consistency_alerts"):
        has_stat_finding = any(
            isinstance(f, dict) and f.get("method_dimension") == "result_reporting" and f.get("category") != "passed"
            for f in findings
        )
        if not has_stat_finding:
            errors.append("MISSED_MATH_CONSISTENCY_ALERT: inspection detected deterministic CI/p/% contradiction but no result_reporting finding reported")

    report = {
        "passed": len(errors) == 0,
        "case_id": data.get("case_id"),
        "findings_count": len(findings),
        "evidence_count": len(ev_list),
        "errors": errors,
        "warnings": warnings,
    }
    return len(errors) == 0, report


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic auditor for methodology & stats review outputs.")
    parser.add_argument("--case-json", type=Path, default=Path("/input/case.json"))
    parser.add_argument("--inspection-json", type=Path, default=None)
    parser.add_argument("--index-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    ok, report = audit_output(args.case_json, args.out_dir, args.inspection_json, args.index_json)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
