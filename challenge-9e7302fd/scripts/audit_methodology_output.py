#!/usr/bin/env python3
"""
Non-deadlocking post-generation auditor for Research Methodology & Statistical
Review (challenge-9e7302fd). Shares discovery & normalization from inspect_methodology_stats.py.
"""

from __future__ import annotations

import argparse, importlib.util, json, re
from pathlib import Path
from typing import Any


def _load_shared():
    sp = Path(__file__).resolve().parent / "inspect_methodology_stats.py"
    spec = importlib.util.spec_from_file_location("_shared_meth", str(sp))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


_SHARED = _load_shared()
discover_input_dir, discover_case_json, norm_ws = _SHARED.discover_input_dir, _SHARED.discover_case_json, _SHARED.norm_ws
TOP_LEVEL_KEYS = set(_SHARED.TOP_LEVEL_KEYS)

REQUIRED_GENERAL_FACETS = {"factual_verification", "citation_support", "method_design", "statistical_reporting", "argument_chain", "academic_norms"}
REQUIRED_METHOD_DIMENSIONS = {"study_design", "variable_definition", "statistical_methods", "sample_size_power", "result_reporting"}
VALID_CATEGORIES = {"factual_error", "insufficient_evidence", "compliance_issue", "advisory", "passed"}
VALID_GAP_TYPES = {"not_reported", "methodological_error", "reporting_contradiction", "acceptable_with_caveat", "compliant"}
VALID_SEVERITIES = {"critical", "major", "minor", "info"}
VALID_VERIFY_STATUS = {"verified_defect", "pending_review", "passed", "not_applicable"}
VALID_STATUS_CODES = {"success", "partial", "unable_to_determine", "refused", "failed"}
VAGUE_REC_RE = re.compile(r"^(?:建议修改|请修改|统计方法不当|建议补充样本量说明|建议补充方法学说明|建议核实|needs\s+revision|improve\s+statistics)\.?$", re.I)
STAT_TOKEN_RE = re.compile(r"(?:\b[Nn]\s*=\s*\d+(?:\.\d+)?|\bp\s*[<=>]\s*0?\.\d+|\b(?:OR|HR|RR|aOR|aHR)\s*=\s*[-+]?\d+(?:\.\d+)?|\b\d+(?:\.\d+)?\s*%)")
PLACEHOLDER_RE = re.compile(r"(?:\b(?:TODO|TBD|FIXME|lorem\s+ipsum|placeholder)\b|\[insert\b[^\]]*\])", re.I)
PATH_EXT_RE = re.compile(r"\.(?:json|md|txt|csv|tsv|pdf|docx|html|xml|yaml|yml)$", re.I)
SENT_OR_TABLE_LOC_RE = re.compile(r"(?:Sent\d+|Para\d+|paragraph\d+|Table|Fig|csv_row\d+|Row\d+)", re.I)


def resolve_audit_paths(case_json: Path | None, input_dir: Path | None, inspection_json: Path | None, out_dir: Path | None) -> tuple[Path | None, Path | None, Path]:
    in_dir = discover_input_dir(input_dir, case_json)
    rcase = discover_case_json(case_json, in_dir)
    rinsp = inspection_json or next((c for c in (Path("/app/work/inspection.json"), Path("./work/inspection.json"), Path("./inspection.json")) if c.exists()), None)
    return rcase, rinsp, out_dir or (Path("/app/output") if Path("/app").exists() else Path("./output"))


def load_source_corpus(inspection_json: Path | None, index_json: Path | None) -> tuple[dict[str, str], dict[tuple[str, int], str], dict[str, dict[str, Any]], dict[str, Any]]:
    insp: dict[str, Any] = {}
    if inspection_json and inspection_json.exists():
        try: insp = json.loads(inspection_json.read_text(encoding="utf-8"))
        except Exception: insp = {}
        if index_json is None and (inspection_json.parent / "source_index.json").exists():
            index_json = inspection_json.parent / "source_index.json"
    file_texts, page_texts, file_meta = {}, {}, {}
    if index_json and index_json.exists():
        try: idx = json.loads(index_json.read_text(encoding="utf-8"))
        except Exception: idx = {}
        file_meta = {fm["file"]: fm for fm in idx.get("files", [])}
        grouped, by_page = {}, {}
        for ch in idx.get("chunks", []):
            grouped.setdefault(ch["file"], []).append(ch["text"])
            if ch.get("page") is not None: by_page.setdefault((ch["file"], int(ch["page"])), []).append(ch["text"])
        file_texts = {k: norm_ws(" ".join(v)) for k, v in grouped.items()}
        page_texts = {k: norm_ws(" ".join(v)) for k, v in by_page.items()}
    return file_texts, page_texts, file_meta, insp


def _resolve_contract_target(rel: str, out_dir: Path) -> Path:
    s = str(rel).strip()
    for pref in ("/app/output/", "./output/"):
        if s.startswith(pref): s = s[len(pref):]; break
    p = Path(s)
    return p if p.is_absolute() else (out_dir / p)


def check_contract(case_data: dict[str, Any], result_data: dict[str, Any], out_dir: Path, critical_errors: list[str], warnings: list[str]) -> list[Path]:
    contract_files, allowed_names = [], {"result.json"}
    expected_id, actual_id = str(case_data.get("case_id") or "").strip(), str(result_data.get("case_id") or "").strip()
    if expected_id and actual_id != expected_id: critical_errors.append(f"CASE_ID_MISMATCH: expected={expected_id!r}, got={actual_id!r}")
    elif not actual_id: warnings.append("MISSING_CASE_ID: result.json has empty case_id")

    res_val = result_data.get("result")
    if res_val is None or res_val == {} or res_val == [] or (isinstance(res_val, str) and not res_val.strip()):
        critical_errors.append("EMPTY_RESULT_DELIVERABLE: 'result' field is missing or empty")

    missing_top, extra_top = sorted(TOP_LEVEL_KEYS - set(result_data.keys())), sorted(set(result_data.keys()) - TOP_LEVEL_KEYS)
    if missing_top: warnings.append(f"MISSING_UNIFIED_KEYS: {missing_top}")
    if extra_top: critical_errors.append(f"UNEXPECTED_TOP_LEVEL_KEYS: {extra_top}")
    for k, v in result_data.items():
        if k in {"result.json", "result_json"} or (isinstance(v, dict) and v.get("type") == "path"):
            critical_errors.append(f"COPIED_OUTPUT_CONTRACT_PATH_KEY: {k!r}")

    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k, spec in oc.items():
            if not isinstance(spec, dict): continue
            is_path = spec.get("type") == "path" or "path" in spec or "file" in spec or (isinstance(spec.get("value"), str) and ("/" in spec["value"] or PATH_EXT_RE.search(spec["value"])))
            if is_path:
                rel = str(spec.get("value") or spec.get("path") or spec.get("file") or k)
                target = _resolve_contract_target(rel, out_dir)
                allowed_names.add(target.name)
                if spec.get("required", True) and (not target.exists() or target.stat().st_size == 0): critical_errors.append(f"MISSING_CONTRACT_FILE: {rel}")
                elif target.exists() and target.suffix.lower() in {".md", ".txt", ".json", ".csv", ".tsv"}: contract_files.append(target)
            elif not ((k in result_data and result_data[k] not in (None, "", [], {})) or (isinstance(res_val, dict) and k in res_val and res_val[k] not in (None, "", [], {}))):
                warnings.append(f"MISSING_CONTRACT_FIELD: {k}")

    for child in sorted(out_dir.iterdir()):
        if not child.name.startswith(".") and child.name not in allowed_names:
            critical_errors.append(f"UNREQUESTED_SIDECAR_FILE: {child.name}")
    return contract_files


def scan_placeholders(obj: Any, full_corpus: str, critical_errors: list[str], path: str = "$") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items(): scan_placeholders(v, full_corpus, critical_errors, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj): scan_placeholders(item, full_corpus, critical_errors, f"{path}[{idx}]")
    elif isinstance(obj, str):
        m = PLACEHOLDER_RE.search(obj)
        if m and not ((path.endswith(".source_quote") or path.endswith(".verbatim_excerpt")) and full_corpus and norm_ws(obj) in full_corpus):
            critical_errors.append(f"UNREPLACED_PLACEHOLDER[{path}]: {m.group(0)!r}")


def audit_output(case_json: Path | None, out_dir: Path, inspection_json: Path | None, index_json: Path | None) -> tuple[bool, dict[str, Any]]:
    critical_errors, warnings, case_data = [], [], {}
    if case_json and case_json.exists():
        try:
            loaded = json.loads(case_json.read_text(encoding="utf-8"))
            if isinstance(loaded, dict): case_data = loaded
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
            if m: critical_errors.append(f"UNREPLACED_PLACEHOLDER[{cf.name}]: {m.group(0)!r}")

    status_obj = data.get("status")
    status_code = status_obj.get("code") if isinstance(status_obj, dict) else status_obj
    if status_code not in VALID_STATUS_CODES: warnings.append(f"INVALID_STATUS_OBJECT: {status_obj!r}")
    elif insp.get("has_incomplete_extraction") and status_code == "success" and not (data.get("uncertainties") or []):
        warnings.append("DISHONEST_STATUS_ON_INCOMPLETE_INPUT")

    res_obj = data.get("result") if isinstance(data.get("result"), dict) else {}
    fc = res_obj.get("facet_coverage")
    if not isinstance(fc, dict): warnings.append("MISSING_FACET_COVERAGE")
    else:
        if REQUIRED_GENERAL_FACETS - set(fc.keys()): warnings.append(f"MISSING_REQUIRED_FACETS: {sorted(REQUIRED_GENERAL_FACETS - set(fc.keys()))}")
        if REQUIRED_METHOD_DIMENSIONS - set(fc.keys()): warnings.append(f"MISSING_METHOD_DIMENSIONS: {sorted(REQUIRED_METHOD_DIMENSIONS - set(fc.keys()))}")

    ev_list = data.get("evidence")
    if not isinstance(ev_list, list): warnings.append("EVIDENCE_NOT_LIST"); ev_list = []
    ev_ids = set()
    for idx, ev in enumerate(ev_list):
        if not isinstance(ev, dict): warnings.append(f"EVIDENCE_ITEM_NOT_OBJECT[{idx}]"); continue
        eid = str(ev.get("evidence_id", ""))
        if eid: ev_ids.add(eid)
        excerpt, sfile = norm_ws(str(ev.get("verbatim_excerpt", ""))), str(ev.get("source_document_id") or ev.get("source_file") or "")
        if not excerpt: warnings.append(f"EMPTY_EVIDENCE_EXCERPT[{eid or idx}]")
        elif full_corpus and excerpt not in file_texts.get(sfile, full_corpus) and excerpt not in full_corpus:
            warnings.append(f"EVIDENCE_EXCERPT_NOT_FOUND[{eid or idx}]")

    findings = res_obj.get("findings")
    if not isinstance(findings, list): warnings.append("FINDINGS_NOT_LIST"); findings = []
    for idx, f in enumerate(findings):
        if not isinstance(f, dict): warnings.append(f"FINDING_NOT_OBJECT[{idx}]"); continue
        fid, cat, gap, sev, vstat = str(f.get("finding_id") or f"M{idx+1}"), f.get("category"), f.get("reporting_gap_type"), f.get("severity"), f.get("verification_status")
        if cat not in VALID_CATEGORIES: warnings.append(f"INVALID_CATEGORY[{fid}]: {cat!r}")
        if gap not in VALID_GAP_TYPES: warnings.append(f"INVALID_REPORTING_GAP_TYPE[{fid}]: {gap!r}")
        if sev not in VALID_SEVERITIES: warnings.append(f"INVALID_SEVERITY[{fid}]: {sev!r}")
        if vstat not in VALID_VERIFY_STATUS: warnings.append(f"INVALID_VERIFICATION_STATUS[{fid}]: {vstat!r}")
        if gap == "not_reported" and cat == "factual_error": warnings.append(f"NOT_REPORTED_MISLABELED_AS_ERROR[{fid}]")
        if gap in {"methodological_error", "reporting_contradiction"} and cat == "advisory": warnings.append(f"ERROR_DOWNGRADED_TO_ADVISORY[{fid}]")
        if cat == "advisory" and sev == "critical": warnings.append(f"ADVISORY_CANNOT_BE_CRITICAL[{fid}]")
        if not str(f.get("severity_rationale", "")).strip(): warnings.append(f"MISSING_SEVERITY_RATIONALE[{fid}]")
        rec = str(f.get("recommendation", "")).strip()
        if cat != "passed" and (len(rec) < 8 or VAGUE_REC_RE.match(rec)): warnings.append(f"VAGUE_OR_EMPTY_RECOMMENDATION[{fid}]: {rec!r}")
        loc = f.get("location")
        sfile = ""
        if not isinstance(loc, dict) or not str(loc.get("file", "")).strip() or not str(loc.get("locator_string", "")).strip():
            warnings.append(f"MISSING_LOCATION_FIELDS[{fid}]")
        else:
            sfile, loc_str = str(loc.get("file", "")), str(loc.get("locator_string", ""))
            if loc.get("sentence") is None and loc.get("paragraph") is None and not SENT_OR_TABLE_LOC_RE.search(loc_str): warnings.append(f"SECTION_ONLY_LOCATOR[{fid}]: {loc_str!r}")
            if file_meta and sfile not in file_meta and sfile != "task.md": warnings.append(f"UNKNOWN_SOURCE_FILE[{fid}]: {sfile!r}")
            if isinstance(loc.get("page"), int) and sfile in file_meta and file_meta[sfile].get("max_pages") and loc["page"] > file_meta[sfile]["max_pages"]:
                warnings.append(f"PAGE_OUT_OF_RANGE[{fid}]: page={loc['page']}")
        quote = norm_ws(str(f.get("source_quote", "")))
        if not quote: warnings.append(f"EMPTY_SOURCE_QUOTE[{fid}]")
        elif full_corpus:
            t_txt = file_texts.get(sfile, full_corpus)
            if quote not in t_txt and quote not in full_corpus: warnings.append(f"QUOTE_NOT_FOUND_IN_SOURCE[{fid}]: {quote[:80]!r}")
            else:
                if isinstance(loc, dict) and isinstance(loc.get("page"), int) and (sfile, loc["page"]) in page_texts and quote not in page_texts[(sfile, loc["page"])]:
                    warnings.append(f"QUOTE_NOT_ON_DECLARED_PAGE[{fid}]: page={loc['page']}")
                for tok in STAT_TOKEN_RE.findall(quote):
                    if norm_ws(tok) not in t_txt and norm_ws(tok) not in full_corpus: warnings.append(f"SWAPPED_METRIC[{fid}]: {tok!r}")
        if cat != "passed" and not str(f.get("judgment_basis", "")).strip(): warnings.append(f"MISSING_JUDGMENT_BASIS[{fid}]")
        for eid in (f.get("evidence_ids") or []):
            if ev_ids and eid not in ev_ids: warnings.append(f"DANGLING_EVIDENCE_ID[{fid}]: {eid!r}")

    if insp.get("math_consistency_alerts") and not any(isinstance(f, dict) and f.get("method_dimension") == "result_reporting" and f.get("category") != "passed" for f in findings):
        warnings.append("MISSED_MATH_CONSISTENCY_ALERT")
    if insp.get("recalculation_checks", {}).get("discrepancies") and not any(isinstance(f, dict) and f.get("category") == "factual_error" for f in findings):
        warnings.append("MISSED_RECALCULATION_DISCREPANCY")

    passed = len(critical_errors) == 0
    return passed, {"valid": passed, "passed": passed, "case_id": data.get("case_id"), "findings_count": len(findings), "evidence_count": len(ev_list), "critical_errors": critical_errors, "errors": critical_errors, "warnings": warnings}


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
