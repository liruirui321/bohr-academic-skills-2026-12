#!/usr/bin/env python3
"""
Non-deadlocking post-generation auditor for Research Methodology & Statistical
Review (challenge-9e7302fd, V2). Python 3.9+ stdlib-only.

Critical errors (exit 1) are reserved strictly for:
  1. Missing or invalid result.json
  2. Empty deliverable (result empty/missing, or required output_contract path missing/empty)
  3. Missing or mismatched case_id when case.json provides one
  4. Unreplaced placeholders (TODO / TBD / FIXME / lorem ipsum / placeholder / [insert...)

All schema, facet/dimension coverage, locator granularity, quote verification,
not_reported vs error classification, and math/recalculation diagnostics are
emitted as non-blocking advisory `warnings[]` (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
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
PLACEHOLDER_RE = re.compile(r"(?:\b(?:TODO|TBD|FIXME|lorem\s+ipsum|placeholder)\b|\[insert\b[^\]]*\])", re.IGNORECASE)
PATH_EXT_RE = re.compile(r"\.(?:json|md|txt|csv|tsv|pdf|docx|html|xml|yaml|yml)$", re.IGNORECASE)
SENT_OR_TABLE_LOC_RE = re.compile(r"(?:Sent\d+|Para\d+|paragraph\d+|Table|Fig|csv_row\d+|Row\d+)", re.IGNORECASE)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def resolve_audit_paths(
    case_json: Path | None,
    input_dir: Path | None,
    inspection_json: Path | None,
    out_dir: Path | None,
) -> tuple[Path | None, Path | None, Path]:
    in_dir = input_dir or (case_json.parent if case_json else None)
    if in_dir is None:
        for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
            if cand.exists() and cand.is_dir():
                in_dir = cand
                break

    rcase = case_json
    if rcase is None and in_dir is not None:
        cand = in_dir / "case.json"
        if cand.exists():
            rcase = cand
    elif rcase is not None and not rcase.exists():
        rcase = None

    rinsp = inspection_json
    if rinsp is None:
        for cand in (Path("/app/work/inspection.json"), Path("./work/inspection.json"), Path("./inspection.json")):
            if cand.exists():
                rinsp = cand
                break

    rout = out_dir or (Path("/app/output") if Path("/app").exists() else Path("./output"))
    return rcase, rinsp, rout


def load_source_corpus(inspection_json: Path | None, index_json: Path | None) -> tuple[dict[str, str], dict[tuple[str, int], str], dict[str, dict[str, Any]], dict[str, Any]]:
    insp: dict[str, Any] = {}
    if inspection_json and inspection_json.exists():
        try:
            insp = json.loads(inspection_json.read_text(encoding="utf-8"))
        except Exception:
            insp = {}
        if index_json is None:
            cand = inspection_json.parent / "source_index.json"
            if cand.exists():
                index_json = cand
    file_texts: dict[str, str] = {}
    page_texts: dict[tuple[str, int], str] = {}
    file_meta: dict[str, dict[str, Any]] = {}
    if index_json and index_json.exists():
        try:
            idx = json.loads(index_json.read_text(encoding="utf-8"))
        except Exception:
            idx = {}
        for fm in idx.get("files", []):
            file_meta[fm["file"]] = fm
        grouped: dict[str, list[str]] = {}
        by_page: dict[tuple[str, int], list[str]] = {}
        for ch in idx.get("chunks", []):
            grouped.setdefault(ch["file"], []).append(ch["text"])
            if ch.get("page") is not None:
                by_page.setdefault((ch["file"], int(ch["page"])), []).append(ch["text"])
        for fname, parts in grouped.items():
            file_texts[fname] = norm_ws(" ".join(parts))
        for k, parts in by_page.items():
            page_texts[k] = norm_ws(" ".join(parts))
    return file_texts, page_texts, file_meta, insp


def _resolve_contract_target(rel: str, out_dir: Path) -> Path:
    s = str(rel).strip()
    if s.startswith("/app/output/"):
        s = s[len("/app/output/"):]
    elif s.startswith("./output/"):
        s = s[len("./output/"):]
    p = Path(s)
    return p if p.is_absolute() else (out_dir / p)


def check_contract(case_data: dict[str, Any], result_data: dict[str, Any], out_dir: Path, critical_errors: list[str], warnings: list[str]) -> list[Path]:
    contract_files: list[Path] = []
    expected_id = str(case_data.get("case_id") or "").strip()
    actual_id = str(result_data.get("case_id") or "").strip()
    if expected_id and actual_id != expected_id:
        critical_errors.append(f"CASE_ID_MISMATCH: expected={expected_id!r}, got={actual_id!r}")
    elif not actual_id:
        warnings.append("MISSING_CASE_ID: result.json has empty case_id")

    res_val = result_data.get("result")
    if res_val is None or res_val == {} or res_val == [] or (isinstance(res_val, str) and not res_val.strip()):
        critical_errors.append("EMPTY_RESULT_DELIVERABLE: 'result' field is missing or empty")

    for key in ("evidence", "status", "uncertainties"):
        if key not in result_data:
            warnings.append(f"MISSING_UNIFIED_KEY: {key}")

    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k, spec in oc.items():
            if isinstance(spec, dict):
                is_path = spec.get("type") == "path" or "path" in spec or "file" in spec or (
                    isinstance(spec.get("value"), str) and ("/" in spec["value"] or PATH_EXT_RE.search(spec["value"]))
                )
                if is_path:
                    rel = str(spec.get("value") or spec.get("path") or spec.get("file") or k)
                    target = _resolve_contract_target(rel, out_dir)
                    if spec.get("required", True) and (not target.exists() or target.stat().st_size == 0):
                        critical_errors.append(f"MISSING_CONTRACT_FILE: {rel}")
                    elif target.exists() and target.suffix.lower() in {".md", ".txt", ".json", ".csv", ".tsv"}:
                        contract_files.append(target)
                else:
                    in_top = k in result_data and result_data[k] not in (None, "", [], {})
                    in_res = isinstance(res_val, dict) and k in res_val and res_val[k] not in (None, "", [], {})
                    if not (in_top or in_res):
                        warnings.append(f"MISSING_CONTRACT_FIELD: {k}")
    return contract_files


def scan_placeholders(obj: Any, full_corpus: str, critical_errors: list[str], path: str = "$") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            scan_placeholders(v, full_corpus, critical_errors, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            scan_placeholders(item, full_corpus, critical_errors, f"{path}[{idx}]")
    elif isinstance(obj, str):
        m = PLACEHOLDER_RE.search(obj)
        if m:
            if (path.endswith(".source_quote") or path.endswith(".verbatim_excerpt")) and full_corpus and norm_ws(obj) in full_corpus:
                return
            critical_errors.append(f"UNREPLACED_PLACEHOLDER[{path}]: {m.group(0)!r}")


def audit_output(
    case_json: Path | None,
    out_dir: Path,
    inspection_json: Path | None,
    index_json: Path | None,
) -> tuple[bool, dict[str, Any]]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json and case_json.exists():
        try:
            loaded = json.loads(case_json.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
        except Exception as exc:
            warnings.append(f"INVALID_CASE_JSON: {exc}")

    result_path = out_dir / "result.json"
    if not result_path.exists():
        critical_errors.append("MISSING_RESULT_JSON")
        return False, {"valid": False, "passed": False, "critical_errors": critical_errors, "errors": critical_errors, "warnings": warnings}

    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        critical_errors.append(f"INVALID_RESULT_JSON: {exc}")
        return False, {"valid": False, "passed": False, "critical_errors": critical_errors, "errors": critical_errors, "warnings": warnings}

    if not isinstance(data, dict):
        critical_errors.append("RESULT_JSON_NOT_OBJECT")
        return False, {"valid": False, "passed": False, "critical_errors": critical_errors, "errors": critical_errors, "warnings": warnings}

    contract_files = check_contract(case_data, data, out_dir, critical_errors, warnings)
    file_texts, page_texts, file_meta, insp = load_source_corpus(inspection_json, index_json)
    full_corpus = norm_ws(" ".join(file_texts.values()))

    scan_placeholders(data, full_corpus, critical_errors)
    for cf in contract_files:
        if cf.resolve() != result_path.resolve():
            m = PLACEHOLDER_RE.search(cf.read_text(encoding="utf-8", errors="replace"))
            if m:
                critical_errors.append(f"UNREPLACED_PLACEHOLDER[{cf.name}]: {m.group(0)!r}")

    status_obj = data.get("status")
    status_code = status_obj.get("code") if isinstance(status_obj, dict) else status_obj
    if status_code not in VALID_STATUS_CODES:
        warnings.append(f"INVALID_STATUS_OBJECT: {status_obj!r}")
    elif insp.get("has_incomplete_extraction") and status_code == "success" and not (data.get("uncertainties") or []):
        warnings.append("DISHONEST_STATUS_ON_INCOMPLETE_INPUT")

    res_obj = data.get("result") if isinstance(data.get("result"), dict) else {}
    fc = res_obj.get("facet_coverage")
    if not isinstance(fc, dict):
        warnings.append("MISSING_FACET_COVERAGE")
    else:
        missing_gen = sorted(REQUIRED_GENERAL_FACETS - set(fc.keys()))
        missing_dim = sorted(REQUIRED_METHOD_DIMENSIONS - set(fc.keys()))
        if missing_gen:
            warnings.append(f"MISSING_REQUIRED_FACETS: {missing_gen}")
        if missing_dim:
            warnings.append(f"MISSING_METHOD_DIMENSIONS: {missing_dim}")

    ev_list = data.get("evidence")
    if not isinstance(ev_list, list):
        warnings.append("EVIDENCE_NOT_LIST")
        ev_list = []
    ev_ids: set[str] = set()
    for idx, ev in enumerate(ev_list):
        if not isinstance(ev, dict):
            warnings.append(f"EVIDENCE_ITEM_NOT_OBJECT[{idx}]")
            continue
        eid = str(ev.get("evidence_id", ""))
        if eid:
            ev_ids.add(eid)
        excerpt = norm_ws(str(ev.get("verbatim_excerpt", "")))
        sfile = str(ev.get("source_file", ""))
        if not excerpt:
            warnings.append(f"EMPTY_EVIDENCE_EXCERPT[{eid or idx}]")
        elif full_corpus:
            target_text = file_texts.get(sfile, full_corpus)
            if excerpt not in target_text and excerpt not in full_corpus:
                warnings.append(f"EVIDENCE_EXCERPT_NOT_FOUND[{eid or idx}]")

    findings = res_obj.get("findings")
    if not isinstance(findings, list):
        warnings.append("FINDINGS_NOT_LIST")
        findings = []

    for idx, f in enumerate(findings):
        if not isinstance(f, dict):
            warnings.append(f"FINDING_NOT_OBJECT[{idx}]")
            continue
        fid = str(f.get("finding_id") or f"M{idx+1}")
        cat, gap, sev, vstat = f.get("category"), f.get("reporting_gap_type"), f.get("severity"), f.get("verification_status")
        if cat not in VALID_CATEGORIES:
            warnings.append(f"INVALID_CATEGORY[{fid}]: {cat!r}")
        if gap not in VALID_GAP_TYPES:
            warnings.append(f"INVALID_REPORTING_GAP_TYPE[{fid}]: {gap!r}")
        if sev not in VALID_SEVERITIES:
            warnings.append(f"INVALID_SEVERITY[{fid}]: {sev!r}")
        if vstat not in VALID_VERIFY_STATUS:
            warnings.append(f"INVALID_VERIFICATION_STATUS[{fid}]: {vstat!r}")
        if gap == "not_reported" and cat == "factual_error":
            warnings.append(f"NOT_REPORTED_MISLABELED_AS_ERROR[{fid}]")
        if gap in {"methodological_error", "reporting_contradiction"} and cat == "advisory":
            warnings.append(f"ERROR_DOWNGRADED_TO_ADVISORY[{fid}]")
        if cat == "advisory" and sev == "critical":
            warnings.append(f"ADVISORY_CANNOT_BE_CRITICAL[{fid}]")
        if not str(f.get("severity_rationale", "")).strip():
            warnings.append(f"MISSING_SEVERITY_RATIONALE[{fid}]")

        rec = str(f.get("recommendation", "")).strip()
        if cat != "passed" and (len(rec) < 8 or VAGUE_REC_RE.match(rec)):
            warnings.append(f"VAGUE_OR_EMPTY_RECOMMENDATION[{fid}]: {rec!r}")

        loc = f.get("location")
        sfile = ""
        if not isinstance(loc, dict) or not str(loc.get("file", "")).strip() or not str(loc.get("locator_string", "")).strip():
            warnings.append(f"MISSING_LOCATION_FIELDS[{fid}]")
        else:
            sfile = str(loc.get("file", ""))
            loc_str = str(loc.get("locator_string", ""))
            if loc.get("sentence") is None and loc.get("paragraph") is None and not SENT_OR_TABLE_LOC_RE.search(loc_str):
                warnings.append(f"SECTION_ONLY_LOCATOR[{fid}]: {loc_str!r}")
            if file_meta and sfile not in file_meta and sfile != "task.md":
                warnings.append(f"UNKNOWN_SOURCE_FILE[{fid}]: {sfile!r}")
            page = loc.get("page")
            if isinstance(page, int) and sfile in file_meta and file_meta[sfile].get("max_pages") and page > file_meta[sfile]["max_pages"]:
                warnings.append(f"PAGE_OUT_OF_RANGE[{fid}]: page={page}")

        quote = norm_ws(str(f.get("source_quote", "")))
        if not quote:
            warnings.append(f"EMPTY_SOURCE_QUOTE[{fid}]")
        elif full_corpus:
            target_text = file_texts.get(sfile, full_corpus)
            if quote not in target_text and quote not in full_corpus:
                warnings.append(f"QUOTE_NOT_FOUND_IN_SOURCE[{fid}]: {quote[:80]!r}")
            else:
                page = loc.get("page") if isinstance(loc, dict) else None
                if isinstance(page, int) and (sfile, page) in page_texts and quote not in page_texts[(sfile, page)]:
                    warnings.append(f"QUOTE_NOT_ON_DECLARED_PAGE[{fid}]: page={page}")
                for tok in STAT_TOKEN_RE.findall(quote):
                    if norm_ws(tok) not in target_text and norm_ws(tok) not in full_corpus:
                        warnings.append(f"SWAPPED_METRIC[{fid}]: {tok!r}")

        if cat != "passed" and not str(f.get("judgment_basis", "")).strip():
            warnings.append(f"MISSING_JUDGMENT_BASIS[{fid}]")
        for eid in (f.get("evidence_ids") or []):
            if ev_ids and eid not in ev_ids:
                warnings.append(f"DANGLING_EVIDENCE_ID[{fid}]: {eid!r}")

    if insp.get("math_consistency_alerts"):
        if not any(isinstance(f, dict) and f.get("method_dimension") == "result_reporting" and f.get("category") != "passed" for f in findings):
            warnings.append("MISSED_MATH_CONSISTENCY_ALERT")

    if insp.get("recalculation_checks", {}).get("discrepancies"):
        if not any(isinstance(f, dict) and f.get("category") == "factual_error" for f in findings):
            warnings.append("MISSED_RECALCULATION_DISCREPANCY")

    passed = len(critical_errors) == 0
    report = {
        "valid": passed,
        "passed": passed,
        "case_id": data.get("case_id"),
        "findings_count": len(findings),
        "evidence_count": len(ev_list),
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
    }
    return passed, report


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking auditor for methodology & stats review outputs.")
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--inspection-json", type=Path, default=None)
    parser.add_argument("--index-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    rcase, rinsp, rout = resolve_audit_paths(args.case_json, args.input_dir, args.inspection_json, args.out_dir)
    ok, report = audit_output(rcase, rout, rinsp, args.index_json)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
