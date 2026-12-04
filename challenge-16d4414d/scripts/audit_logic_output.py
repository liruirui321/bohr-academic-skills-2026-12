#!/usr/bin/env python3
"""
Non-deadlocking post-generation auditor for Paper Logic & Argumentation Review
(challenge-16d4414d).
Python 3.9+ stdlib-only.

Critical errors (exit 1) are reserved strictly for:
  1. Missing or invalid result.json
  2. Empty deliverable (result empty/missing, or required output_contract path missing/empty)
  3. Missing or mismatched case_id when case.json provides one
  4. Unreplaced placeholders (TODO / TBD / FIXME / lorem ipsum / placeholder / [insert...)

All style, schema, locator granularity, quote verification, and attribution
diagnostics are emitted as non-blocking advisory `warnings[]` (exit 0).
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
REQUIRED_LOGIC_DIMENSIONS = {
    "claim_extraction",
    "evidence_support",
    "inference_chain",
    "section_coherence",
    "severity_and_revision",
}
VALID_CATEGORIES = {"factual_error", "insufficient_evidence", "compliance_issue", "advisory", "passed"}
VALID_ATTRIBUTIONS = {"author_claim", "attributed_viewpoint", "hypothetical_or_control", "cross_section_comparison"}
VALID_SEVERITIES = {"critical", "major", "minor", "info"}
VALID_VERIFY_STATUS = {"verified_defect", "pending_review", "passed", "not_applicable"}
VALID_STATUS_CODES = {"success", "partial", "unable_to_determine", "refused", "failed"}

VAGUE_REC_RE = re.compile(
    r"^(?:建议补充论证|建议加强逻辑|建议修改|请修改|本文结构完整|论证较为充分|improve\s+logic|needs\s+more\s+evidence|strengthen\s+argument)\.?$",
    re.IGNORECASE,
)
THIRD_PARTY_OR_CONTROL_QUOTE_RE = re.compile(
    r"^(?:according\s+to\s+[A-Z]|previous\s+stud(?:y|ies)\s+(?:argued|claimed|suggested)|prior\s+(?:work|studies)|"
    r"in\s+the\s+(?:negative|positive|vehicle|sham|placebo)\s+control|in\s+the\s+control\s+group|"
    r"assuming\s+(?:a|an|that)|suppose\s+that|hypothetical|counterfactual|"
    r"[A-Z][A-Za-z\-]+\s*\(\s*(?:19|20)\d{2}[a-z]?\s*\)\s*(?:argued|claimed|suggested|reported)|"
    r"前人认为|既往研究认为|在阴性对照组中|在对照组中|假定|假设情形)",
    re.IGNORECASE,
)
SENT_OR_TABLE_LOC_RE = re.compile(r"(?:Sent\d+|Para\d+|paragraph\d+|Table|Fig|Line\d+|Row\d+)", re.IGNORECASE)
NUM_TOKEN_RE = re.compile(r"(?:\b[Nn]\s*=\s*\d+(?:\.\d+)?|\bp\s*[<=>]\s*0?\.\d+|\b\d+(?:\.\d+)?\s*%)")
PLACEHOLDER_RE = re.compile(
    r"(?:\b(?:TODO|TBD|FIXME|lorem\s+ipsum|placeholder)\b|\[insert\b[^\]]*\])",
    re.IGNORECASE,
)
PATH_EXT_RE = re.compile(r"\.(?:json|md|txt|csv|tsv|pdf|docx|html|xml|yaml|yml)$", re.IGNORECASE)


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def discover_input_dir(
    input_dir: Path | None,
    case_json: Path | None,
) -> Path | None:
    if input_dir is not None:
        return input_dir
    if case_json is not None:
        return case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            return cand
    return None


def resolve_audit_paths(
    case_json: Path | None,
    task_md: Path | None,
    input_dir: Path | None,
    inspection_json: Path | None,
    out_dir: Path | None,
) -> tuple[Path | None, Path | None, Path | None, Path]:
    resolved_input_dir = discover_input_dir(input_dir, case_json)
    search_dirs: list[Path] = []
    if resolved_input_dir is not None:
        search_dirs.append(resolved_input_dir)
    for d in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if d not in search_dirs:
            search_dirs.append(d)

    resolved_case = case_json
    if resolved_case is None:
        for d in search_dirs:
            cand = d / "case.json"
            if cand.exists():
                resolved_case = cand
                break
        if resolved_case is None and (Path.cwd() / "case.json").exists():
            resolved_case = Path.cwd() / "case.json"
    elif not resolved_case.exists():
        resolved_case = None

    resolved_task = task_md
    if resolved_task is None:
        for d in search_dirs:
            cand = d / "task.md"
            if cand.exists():
                resolved_task = cand
                break

    resolved_insp = inspection_json
    if resolved_insp is None:
        for cand in [Path("/app/work/inspection.json"), Path("./work/inspection.json"), Path("./inspection.json")]:
            if cand.exists():
                resolved_insp = cand
                break

    resolved_out_dir = out_dir
    if resolved_out_dir is None:
        resolved_out_dir = Path("/app/output") if Path("/app").exists() else Path("./output")

    return resolved_case, resolved_task, resolved_insp, resolved_out_dir


def load_source_corpus(
    inspection_json: Path | None,
    index_json: Path | None,
) -> tuple[dict[str, str], dict[tuple[str, int], str], dict[tuple[str, str], str], dict[str, dict[str, Any]], dict[str, Any]]:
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
    sec_texts: dict[tuple[str, str], str] = {}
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
        by_sec: dict[tuple[str, str], list[str]] = {}
        for ch in idx.get("chunks", []):
            grouped.setdefault(ch["file"], []).append(ch["text"])
            if ch.get("page") is not None:
                by_page.setdefault((ch["file"], int(ch["page"])), []).append(ch["text"])
            if ch.get("section"):
                by_sec.setdefault((ch["file"], ch["section"]), []).append(ch["text"])
        for fname, parts in grouped.items():
            file_texts[fname] = norm_ws(" ".join(parts))
        for k, parts in by_page.items():
            page_texts[k] = norm_ws(" ".join(parts))
        for k, parts in by_sec.items():
            sec_texts[k] = norm_ws(" ".join(parts))
    return file_texts, page_texts, sec_texts, file_meta, insp


def _resolve_contract_target(rel: str, out_dir: Path) -> Path:
    s = str(rel).strip()
    if s.startswith("/app/output/"):
        s = s[len("/app/output/"):]
    elif s.startswith("./output/"):
        s = s[len("./output/"):]
    p = Path(s)
    if p.is_absolute():
        return p
    return out_dir / p


def check_contract(
    case_data: dict[str, Any],
    result_data: dict[str, Any],
    out_dir: Path,
    critical_errors: list[str],
    warnings: list[str],
) -> list[Path]:
    contract_text_files: list[Path] = []
    expected_id = str(case_data.get("case_id") or "").strip()
    actual_id = str(result_data.get("case_id") or "").strip()
    if expected_id:
        if not actual_id or actual_id != expected_id:
            critical_errors.append(f"CASE_ID_MISMATCH: expected={expected_id!r}, got={actual_id!r}")
    elif not actual_id:
        warnings.append("MISSING_CASE_ID: result.json has empty case_id (case.json absent or omits case_id)")

    # Deliverable emptiness check on `result`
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
                is_path = (
                    spec.get("type") == "path"
                    or "path" in spec
                    or "file" in spec
                    or (isinstance(spec.get("value"), str) and ("/" in spec["value"] or PATH_EXT_RE.search(spec["value"])))
                )
                if is_path:
                    rel = str(spec.get("value") or spec.get("path") or spec.get("file") or k)
                    target = _resolve_contract_target(rel, out_dir)
                    required = bool(spec.get("required", True))
                    if not target.exists() or target.stat().st_size == 0:
                        if required:
                            critical_errors.append(f"MISSING_CONTRACT_FILE: {rel}")
                        else:
                            warnings.append(f"OPTIONAL_CONTRACT_FILE_MISSING: {rel}")
                    elif target.suffix.lower() in {".md", ".txt", ".json", ".csv", ".tsv", ".html", ".tex"}:
                        contract_text_files.append(target)
                else:
                    in_top = k in result_data and result_data[k] not in (None, "", [], {})
                    in_res = isinstance(res_val, dict) and k in res_val and res_val[k] not in (None, "", [], {})
                    if not (in_top or in_res):
                        warnings.append(f"MISSING_CONTRACT_FIELD: {k}")
            elif isinstance(spec, str) and (
                k.endswith(("_path", "_file")) or "/" in spec or PATH_EXT_RE.search(spec)
            ):
                target = _resolve_contract_target(spec, out_dir)
                if not target.exists() or target.stat().st_size == 0:
                    critical_errors.append(f"MISSING_CONTRACT_FILE: {spec}")
                elif target.suffix.lower() in {".md", ".txt", ".json", ".csv", ".tsv", ".html", ".tex"}:
                    contract_text_files.append(target)
            elif isinstance(spec, list) and k in {"paths", "files", "required_files", "artifacts"}:
                for item in spec:
                    rel = item.get("path") or item.get("value") if isinstance(item, dict) else str(item)
                    if not rel:
                        continue
                    target = _resolve_contract_target(str(rel), out_dir)
                    if not target.exists() or target.stat().st_size == 0:
                        critical_errors.append(f"MISSING_CONTRACT_FILE: {rel}")
                    elif target.suffix.lower() in {".md", ".txt", ".json", ".csv", ".tsv", ".html", ".tex"}:
                        contract_text_files.append(target)
            else:
                in_top = k in result_data and result_data[k] not in (None, "", [], {})
                in_res = isinstance(res_val, dict) and k in res_val and res_val[k] not in (None, "", [], {})
                if not (in_top or in_res):
                    warnings.append(f"MISSING_CONTRACT_FIELD: {k}")
    elif isinstance(oc, list):
        for item in oc:
            rel = item.get("path") or item.get("value") if isinstance(item, dict) else str(item)
            if rel:
                target = _resolve_contract_target(str(rel), out_dir)
                if not target.exists() or target.stat().st_size == 0:
                    critical_errors.append(f"MISSING_CONTRACT_FILE: {rel}")
                elif target.suffix.lower() in {".md", ".txt", ".json", ".csv", ".tsv", ".html", ".tex"}:
                    contract_text_files.append(target)

    return contract_text_files


def scan_placeholders(
    obj: Any,
    full_corpus: str,
    critical_errors: list[str],
    path: str = "$",
) -> None:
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
    case_json_found = False
    if case_json is not None and case_json.exists():
        try:
            loaded = json.loads(case_json.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
                case_json_found = True
            else:
                warnings.append("CASE_JSON_NOT_OBJECT")
        except Exception as exc:
            warnings.append(f"INVALID_CASE_JSON: {exc}")

    result_path = out_dir / "result.json"
    if not result_path.exists():
        critical_errors.append("MISSING_RESULT_JSON")
        return False, {
            "passed": False,
            "case_id": case_data.get("case_id"),
            "case_json_found": case_json_found,
            "findings_count": 0,
            "evidence_count": 0,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "errors": critical_errors,
        }

    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        critical_errors.append(f"INVALID_RESULT_JSON: {exc}")
        return False, {
            "passed": False,
            "case_id": case_data.get("case_id"),
            "case_json_found": case_json_found,
            "findings_count": 0,
            "evidence_count": 0,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "errors": critical_errors,
        }

    if not isinstance(data, dict):
        critical_errors.append("RESULT_JSON_NOT_OBJECT")
        return False, {
            "passed": False,
            "case_id": case_data.get("case_id"),
            "case_json_found": case_json_found,
            "findings_count": 0,
            "evidence_count": 0,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "errors": critical_errors,
        }

    contract_files = check_contract(case_data, data, out_dir, critical_errors, warnings)
    file_texts, page_texts, sec_texts, file_meta, insp = load_source_corpus(inspection_json, index_json)
    full_corpus = norm_ws(" ".join(file_texts.values()))

    scan_placeholders(data, full_corpus, critical_errors)
    for cf in contract_files:
        if cf.resolve() == result_path.resolve():
            continue
        try:
            txt = cf.read_text(encoding="utf-8", errors="replace")
            m = PLACEHOLDER_RE.search(txt)
            if m:
                critical_errors.append(f"UNREPLACED_PLACEHOLDER[{cf.name}]: {m.group(0)!r}")
        except Exception:
            pass

    status_obj = data.get("status")
    if not isinstance(status_obj, dict) or status_obj.get("code") not in VALID_STATUS_CODES:
        warnings.append("INVALID_STATUS_OBJECT")
    elif insp.get("has_incomplete_extraction") and status_obj.get("code") == "success":
        if not (data.get("uncertainties") or []):
            warnings.append("DISHONEST_STATUS_ON_INCOMPLETE_INPUT")

    res_obj = data.get("result")
    if not isinstance(res_obj, dict):
        warnings.append("RESULT_FIELD_NOT_OBJECT")
        res_obj = {}

    fc = res_obj.get("facet_coverage")
    if not isinstance(fc, dict):
        warnings.append("MISSING_FACET_COVERAGE")
    else:
        missing_gen = sorted(REQUIRED_GENERAL_FACETS - set(fc.keys()))
        missing_dim = sorted(REQUIRED_LOGIC_DIMENSIONS - set(fc.keys()))
        if missing_gen:
            warnings.append(f"MISSING_REQUIRED_FACETS: {missing_gen}")
        if missing_dim:
            warnings.append(f"MISSING_LOGIC_DIMENSIONS: {missing_dim}")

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
        fid = str(f.get("finding_id") or f"L{idx+1}")
        cat = f.get("category")
        dim = f.get("logic_dimension")
        attr = f.get("claim_attribution")
        sev = f.get("severity")
        vstat = f.get("verification_status")

        if cat not in VALID_CATEGORIES:
            warnings.append(f"INVALID_CATEGORY[{fid}]: {cat!r}")
        if dim not in REQUIRED_LOGIC_DIMENSIONS:
            warnings.append(f"INVALID_LOGIC_DIMENSION[{fid}]: {dim!r}")
        if attr not in VALID_ATTRIBUTIONS:
            warnings.append(f"INVALID_CLAIM_ATTRIBUTION[{fid}]: {attr!r}")
        if sev not in VALID_SEVERITIES:
            warnings.append(f"INVALID_SEVERITY[{fid}]: {sev!r}")
        if vstat not in VALID_VERIFY_STATUS:
            warnings.append(f"INVALID_VERIFICATION_STATUS[{fid}]: {vstat!r}")
        if cat == "advisory" and sev == "critical":
            warnings.append(f"ADVISORY_CANNOT_BE_CRITICAL[{fid}]")
        if not str(f.get("severity_rationale", "")).strip():
            warnings.append(f"MISSING_SEVERITY_RATIONALE[{fid}]")

        rec = str(f.get("recommendation", "")).strip()
        if cat != "passed" and (len(rec) < 10 or VAGUE_REC_RE.match(rec)):
            warnings.append(f"VAGUE_OR_EMPTY_RECOMMENDATION[{fid}]: {rec!r}")

        loc = f.get("location")
        sfile = ""
        if not isinstance(loc, dict) or not str(loc.get("file", "")).strip() or not str(loc.get("locator_string", "")).strip():
            warnings.append(f"MISSING_LOCATION_FIELDS[{fid}]")
        else:
            sfile = str(loc.get("file", ""))
            loc_str = str(loc.get("locator_string", ""))
            if loc.get("sentence") is None and not SENT_OR_TABLE_LOC_RE.search(loc_str):
                warnings.append(f"SECTION_ONLY_LOCATOR[{fid}]: must provide sentence/paragraph/table granularity, got {loc_str!r}")
            if file_meta and sfile not in file_meta and sfile != "task.md":
                warnings.append(f"UNKNOWN_SOURCE_FILE[{fid}]: {sfile!r}")
            page = loc.get("page")
            if page is not None:
                if not isinstance(page, int) or page < 1:
                    warnings.append(f"INVALID_PAGE_NUMBER[{fid}]: {page!r}")
                elif sfile in file_meta and file_meta[sfile].get("max_pages") and page > file_meta[sfile]["max_pages"]:
                    warnings.append(f"PAGE_OUT_OF_RANGE[{fid}]: page={page}")

        quote = norm_ws(str(f.get("source_quote", "")))
        if not quote:
            warnings.append(f"EMPTY_SOURCE_QUOTE[{fid}]")
        else:
            if attr == "author_claim" and THIRD_PARTY_OR_CONTROL_QUOTE_RE.search(quote) and cat in {"factual_error", "insufficient_evidence"}:
                warnings.append(f"ATTRIBUTED_OR_CONTROL_MISREAD[{fid}]: quote begins with third-party/control/hypothetical marker yet labeled author_claim defect")
            if full_corpus:
                target_text = file_texts.get(sfile, full_corpus)
                if quote not in target_text and quote not in full_corpus:
                    warnings.append(f"QUOTE_NOT_FOUND_IN_SOURCE[{fid}]: {quote[:80]!r}")
                else:
                    page = loc.get("page") if isinstance(loc, dict) else None
                    sec = str(loc.get("section", "")) if isinstance(loc, dict) else ""
                    if isinstance(page, int) and (sfile, page) in page_texts and quote not in page_texts[(sfile, page)]:
                        warnings.append(f"QUOTE_NOT_ON_DECLARED_PAGE[{fid}]: page={page}")
                    if sec and (sfile, sec) in sec_texts and quote not in sec_texts[(sfile, sec)]:
                        warnings.append(f"QUOTE_NOT_IN_DECLARED_SECTION[{fid}]: section={sec!r}")
                    for tok in NUM_TOKEN_RE.findall(quote):
                        if norm_ws(tok) not in target_text and norm_ws(tok) not in full_corpus:
                            warnings.append(f"SWAPPED_METRIC[{fid}]: {tok!r}")

        if cat != "passed" and not str(f.get("judgment_basis", "")).strip():
            warnings.append(f"MISSING_JUDGMENT_BASIS[{fid}]")

        for eid in (f.get("evidence_ids") or []):
            if ev_ids and eid not in ev_ids:
                warnings.append(f"DANGLING_EVIDENCE_ID[{fid}]: {eid!r}")

    passed = len(critical_errors) == 0
    report = {
        "passed": passed,
        "case_id": data.get("case_id"),
        "case_json_found": case_json_found,
        "findings_count": len(findings),
        "evidence_count": len(ev_list),
        "critical_errors": critical_errors,
        "warnings": warnings,
        "errors": critical_errors,
    }
    return passed, report


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking auditor for paper logic & argumentation outputs.")
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--inspection-json", type=Path, default=None)
    parser.add_argument("--index-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    resolved_case, _resolved_task, resolved_insp, resolved_out_dir = resolve_audit_paths(
        args.case_json,
        args.task_md,
        args.input_dir,
        args.inspection_json,
        args.out_dir,
    )

    ok, report = audit_output(resolved_case, resolved_out_dir, resolved_insp, args.index_json)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
