#!/usr/bin/env python3
"""
Deterministic non-deadlocking post-generation auditor for Citation & Fact Verification (challenge-cbe96f01, V2).
Python 3.9+ stdlib-only.
Critical errors (exit 1) are strictly reserved for:
  1. Missing or invalid result.json
  2. Empty deliverable (result missing/empty or required output_contract path/field missing/empty)
  3. Missing/mismatched case_id when case.json provides one
  4. Unreplaced placeholders (TODO / TBD / FIXME / lorem ipsum / placeholder / [insert...)
All style, schema, quote-matching, locator, and facet diagnostics are emitted as advisory warnings[] (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REQUIRED_FACETS = {
    "factual_verification",
    "citation_support",
    "method_design",
    "statistical_reporting",
    "argument_chain",
    "academic_norms",
}
VALID_CATEGORIES = {"factual_error", "insufficient_evidence", "compliance_issue", "advisory", "passed"}
VALID_SEVERITIES = {"critical", "major", "minor", "info"}
VALID_VERDICTS = {"full_support", "partial_support", "unsupported", "unable_to_determine", "not_applicable"}
VALID_VERIFY_STATUS = {"verified_defect", "pending_review", "passed", "not_applicable"}
VALID_STATUS_CODES = {"success", "partial", "unable_to_determine", "refused", "failed"}
VAGUE_REC_RE = re.compile(
    r"^(?:建议修改|请修改|建议核实|建议完善|建议补充|needs\s+revision|please\s+fix|check\s+this)\.?$",
    re.IGNORECASE,
)
NUM_TOKEN_RE = re.compile(r"(?:\b[Nn]\s*=\s*\d+(?:\.\d+)?|\bp\s*[<=>≤≥]\s*0?\.\d+|\b\d+(?:\.\d+)?\s*%|\[\d+\])")
PLACEHOLDER_RE = re.compile(
    r"(?:\b(?:TODO|TBD|FIXME|lorem\s+ipsum|placeholder)\b|\[insert\b[^\]]*\]?)",
    re.IGNORECASE,
)
PATH_SUFFIXES = (".json", ".md", ".txt", ".csv", ".tsv", ".pdf", ".docx", ".html", ".xml", ".yaml", ".yml")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def auto_discover_input_dir(explicit: Path | None, case_json: Path | None = None) -> Path | None:
    if explicit is not None:
        return explicit
    if case_json is not None and case_json.exists():
        return case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path("./input")):
        if cand.exists() and cand.is_dir():
            if (cand / "case.json").exists() or (cand / "task.md").exists():
                return cand
    for cand in (Path("/input"), Path("/app/input"), Path("./input")):
        if cand.exists() and cand.is_dir():
            return cand
    cwd = Path.cwd()
    if (cwd / "case.json").exists() or (cwd / "task.md").exists():
        return cwd
    return None


def auto_discover_file(explicit: Path | None, candidates: list[Path]) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand
    return None


def default_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    if Path("/app").exists():
        return Path("/app/output")
    return Path("./output")


def is_empty_value(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return not val.strip()
    if isinstance(val, (dict, list)):
        return len(val) == 0
    return False


def load_source_corpus(
    inspection_json: Path | None,
    index_json: Path | None,
) -> tuple[dict[str, str], dict[tuple[str, int], str], dict[str, dict[str, Any]], dict[str, Any]]:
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
            file_texts[fname] = norm_ws("\n".join(parts))
        for k, parts in by_page.items():
            page_texts[k] = norm_ws("\n".join(parts))
    return file_texts, page_texts, file_meta, insp


def scan_placeholders(obj: Any, full_corpus: str, path: str = "$") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            hits.extend(scan_placeholders(v, full_corpus, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            hits.extend(scan_placeholders(item, full_corpus, f"{path}[{i}]"))
    elif isinstance(obj, str):
        key_name = path.rsplit(".", 1)[-1].split("[", 1)[0]
        for m in PLACEHOLDER_RE.finditer(obj):
            tok = m.group(0)
            if key_name in {"source_quote", "verbatim_excerpt"} and full_corpus and tok.lower() in full_corpus.lower():
                continue
            hits.append(f"UNREPLACED_PLACEHOLDER[{path}]: {tok!r}")
    return hits


def check_contract(
    case_data: dict[str, Any],
    result_data: dict[str, Any],
    out_dir: Path,
    full_corpus: str,
    critical_errors: list[str],
    warnings: list[str],
) -> list[Path]:
    contract_text_files: list[Path] = []
    expected_id = str(case_data.get("case_id", "")).strip()
    actual_id = str(result_data.get("case_id", "")).strip()
    if expected_id:
        if not actual_id or actual_id != expected_id:
            critical_errors.append(f"CASE_ID_MISMATCH: expected={expected_id!r}, got={actual_id!r}")
    elif not actual_id:
        warnings.append("MISSING_CASE_ID: no case_id in result.json (case.json absent or omitted case_id)")

    if is_empty_value(result_data.get("result")):
        critical_errors.append("EMPTY_DELIVERABLE: 'result' field is missing or empty")

    for key in ("evidence", "status", "uncertainties"):
        if key not in result_data:
            warnings.append(f"MISSING_UNIFIED_KEY: {key}")

    def check_path_contract(rel_str: str, required: bool) -> None:
        target = out_dir / rel_str
        if not target.exists() or target.stat().st_size == 0:
            if required:
                critical_errors.append(f"MISSING_OR_EMPTY_CONTRACT_FILE: {rel_str}")
            else:
                warnings.append(f"OPTIONAL_CONTRACT_FILE_MISSING: {rel_str}")
            return
        if target.suffix.lower() in {".md", ".txt", ".json", ".csv", ".tsv", ".html", ".xml"}:
            txt = target.read_text(encoding="utf-8", errors="replace")
            if not txt.strip():
                if required:
                    critical_errors.append(f"EMPTY_CONTRACT_FILE: {rel_str}")
                return
            if target.name != "result.json":
                contract_text_files.append(target)

    def check_field_present(field_name: str, required: bool, non_empty: bool = False) -> None:
        in_top = field_name in result_data
        in_res = isinstance(result_data.get("result"), dict) and field_name in result_data["result"]
        if not in_top and not in_res:
            if required:
                critical_errors.append(f"MISSING_CONTRACT_FIELD: {field_name}")
            else:
                warnings.append(f"OPTIONAL_CONTRACT_FIELD_MISSING: {field_name}")
            return
        val = result_data[field_name] if in_top else result_data["result"][field_name]
        if required and (val is None or (isinstance(val, str) and not val.strip()) or (non_empty and is_empty_value(val))):
            critical_errors.append(f"EMPTY_CONTRACT_FIELD: {field_name}")

    oc = case_data.get("output_contract")
    if isinstance(oc, dict):
        for k, spec in oc.items():
            if k == "required_fields" and isinstance(spec, list):
                for fld in spec:
                    if isinstance(fld, str):
                        check_field_present(fld, required=True)
                continue
            if k == "files" and isinstance(spec, list):
                for fspec in spec:
                    if isinstance(fspec, str):
                        check_path_contract(fspec, required=True)
                    elif isinstance(fspec, dict):
                        rel = str(fspec.get("path") or fspec.get("value") or "")
                        if rel:
                            check_path_contract(rel, bool(fspec.get("required", True)))
                continue
            if isinstance(spec, dict):
                req = bool(spec.get("required", True))
                val_str = str(spec.get("value") or spec.get("path") or "")
                is_path = (
                    spec.get("type") == "path"
                    or "path" in spec
                    or (bool(val_str) and (val_str.lower().endswith(PATH_SUFFIXES) or "/" in val_str))
                )
                if is_path:
                    check_path_contract(val_str or k, req)
                else:
                    check_field_present(k, req, non_empty=bool(spec.get("non_empty", False)))
            elif isinstance(spec, str):
                if spec.lower().endswith(PATH_SUFFIXES) or "/" in spec:
                    check_path_contract(spec, required=True)
                else:
                    check_field_present(k, required=True)
            else:
                check_field_present(k, required=True)
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                if item.lower().endswith(PATH_SUFFIXES) or "/" in item:
                    check_path_contract(item, required=True)
                else:
                    check_field_present(item, required=True)
            elif isinstance(item, dict):
                rel = str(item.get("path") or item.get("value") or "")
                req = bool(item.get("required", True))
                if rel:
                    check_path_contract(rel, req)
                elif isinstance(item.get("name"), str):
                    check_field_present(item["name"], req)

    for cf in contract_text_files:
        txt = cf.read_text(encoding="utf-8", errors="replace")
        for m in PLACEHOLDER_RE.finditer(txt):
            tok = m.group(0)
            if full_corpus and tok.lower() in full_corpus.lower():
                continue
            critical_errors.append(f"UNREPLACED_PLACEHOLDER[{cf.name}]: {tok!r}")

    return contract_text_files


def audit_output(
    case_json: Path | None,
    out_dir: Path,
    inspection_json: Path | None,
    index_json: Path | None,
) -> tuple[bool, dict[str, Any]]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json is not None and case_json.exists():
        try:
            loaded = json.loads(case_json.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                case_data = loaded
            else:
                warnings.append("CASE_JSON_NOT_OBJECT")
        except Exception as exc:
            warnings.append(f"CASE_JSON_INVALID: {exc}")
    else:
        warnings.append("CASE_JSON_ABSENT: running in flexible contract-free audit mode")

    result_path = out_dir / "result.json"
    if not result_path.exists() or result_path.stat().st_size == 0:
        critical_errors.append("MISSING_RESULT_JSON")
        return False, {
            "passed": False,
            "case_id": case_data.get("case_id"),
            "findings_count": 0,
            "evidence_count": 0,
            "critical_errors": critical_errors,
            "errors": critical_errors,
            "warnings": warnings,
        }

    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        critical_errors.append(f"INVALID_RESULT_JSON: {exc}")
        return False, {
            "passed": False,
            "case_id": case_data.get("case_id"),
            "findings_count": 0,
            "evidence_count": 0,
            "critical_errors": critical_errors,
            "errors": critical_errors,
            "warnings": warnings,
        }

    if not isinstance(data, dict):
        critical_errors.append("RESULT_JSON_NOT_OBJECT")
        return False, {
            "passed": False,
            "case_id": case_data.get("case_id"),
            "findings_count": 0,
            "evidence_count": 0,
            "critical_errors": critical_errors,
            "errors": critical_errors,
            "warnings": warnings,
        }

    file_texts, page_texts, file_meta, insp = load_source_corpus(inspection_json, index_json)
    full_corpus = norm_ws("\n".join(file_texts.values()))

    check_contract(case_data, data, out_dir, full_corpus, critical_errors, warnings)
    critical_errors.extend(scan_placeholders(data, full_corpus))

    # Advisory diagnostics below (never block with exit 1)
    status_obj = data.get("status")
    if not isinstance(status_obj, dict) or status_obj.get("code") not in VALID_STATUS_CODES:
        warnings.append("INVALID_STATUS_OBJECT")
    else:
        if insp.get("has_incomplete_extraction") and status_obj.get("code") == "success":
            unc = data.get("uncertainties") or []
            if not unc:
                warnings.append(
                    "DISHONEST_STATUS_ON_INCOMPLETE_INPUT: extraction had warnings/scanned PDFs but status=success with empty uncertainties"
                )

    res_obj = data.get("result")
    if not isinstance(res_obj, dict):
        if "result" in data:
            warnings.append("RESULT_FIELD_NOT_OBJECT")
        res_obj = {}

    fc = res_obj.get("facet_coverage")
    if not isinstance(fc, dict):
        warnings.append("MISSING_FACET_COVERAGE")
    else:
        missing_facets = sorted(REQUIRED_FACETS - set(fc.keys()))
        if missing_facets:
            warnings.append(f"MISSING_REQUIRED_FACETS: {missing_facets}")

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
                warnings.append(f"EVIDENCE_EXCERPT_NOT_FOUND[{eid or idx}]: {excerpt[:80]!r}")

    findings = res_obj.get("findings")
    if not isinstance(findings, list):
        warnings.append("FINDINGS_NOT_LIST")
        findings = []

    for idx, f in enumerate(findings):
        if not isinstance(f, dict):
            warnings.append(f"FINDING_NOT_OBJECT[{idx}]")
            continue
        fid = str(f.get("finding_id") or f"F{idx+1}")
        cat = f.get("category")
        sev = f.get("severity")
        vstat = f.get("verification_status")
        if cat not in VALID_CATEGORIES:
            warnings.append(f"INVALID_CATEGORY[{fid}]: {cat!r}")
        if sev not in VALID_SEVERITIES:
            warnings.append(f"INVALID_SEVERITY[{fid}]: {sev!r}")
        if vstat not in VALID_VERIFY_STATUS:
            warnings.append(f"INVALID_VERIFICATION_STATUS[{fid}]: {vstat!r}")
        if cat == "advisory" and sev == "critical":
            warnings.append(f"ADVISORY_CANNOT_BE_CRITICAL[{fid}]")
        if not str(f.get("severity_rationale", "")).strip():
            warnings.append(f"MISSING_SEVERITY_RATIONALE[{fid}]")

        rec = str(f.get("recommendation", "")).strip()
        if cat != "passed" and (len(rec) < 8 or VAGUE_REC_RE.match(rec)):
            warnings.append(f"VAGUE_OR_EMPTY_RECOMMENDATION[{fid}]: {rec!r}")

        if f.get("facet") == "citation_support":
            verdict = f.get("citation_support_verdict")
            if verdict not in VALID_VERDICTS:
                warnings.append(f"INVALID_CITATION_VERDICT[{fid}]: {verdict!r}")
            if verdict == "unable_to_determine" and vstat != "pending_review":
                warnings.append(f"UNVERIFIED_CLAIM_NOT_MARKED_PENDING[{fid}]")

        loc = f.get("location")
        sfile = ""
        if not isinstance(loc, dict) or not str(loc.get("file", "")).strip() or not str(loc.get("locator_string", "")).strip():
            warnings.append(f"MISSING_LOCATION_FIELDS[{fid}]")
        else:
            sfile = str(loc.get("file", ""))
            if file_meta and sfile not in file_meta and sfile != "task.md":
                warnings.append(f"UNKNOWN_SOURCE_FILE[{fid}]: {sfile!r}")
            page = loc.get("page")
            if page is not None:
                if not isinstance(page, int) or page < 1:
                    warnings.append(f"INVALID_PAGE_NUMBER[{fid}]: {page!r}")
                elif sfile in file_meta and file_meta[sfile].get("max_pages") and page > file_meta[sfile]["max_pages"]:
                    warnings.append(f"PAGE_OUT_OF_RANGE[{fid}]: page={page} > max_pages={file_meta[sfile]['max_pages']}")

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
                for tok in NUM_TOKEN_RE.findall(quote):
                    if norm_ws(tok) not in target_text and norm_ws(tok) not in full_corpus:
                        warnings.append(f"SWAPPED_METRIC_OR_CITATION[{fid}]: {tok!r}")
        if full_corpus:
            claim_str = str(f.get("claim_or_target", ""))
            for cref in re.findall(r"\[\d+\]", claim_str):
                if cref not in full_corpus:
                    warnings.append(f"FABRICATED_CITATION_REF[{fid}]: {cref!r} not in source")

        if cat != "passed" and not str(f.get("judgment_basis", "")).strip():
            warnings.append(f"MISSING_JUDGMENT_BASIS[{fid}]")

        f_eids = f.get("evidence_ids") or []
        if isinstance(f_eids, list):
            for eid in f_eids:
                if ev_ids and eid not in ev_ids:
                    warnings.append(f"DANGLING_EVIDENCE_ID[{fid}]: {eid!r}")

    if not findings and not (res_obj.get("pending_review_items") or res_obj.get("unchecked_items")):
        warnings.append("NO_FINDINGS_OR_UNCHECKED_ITEMS")

    report = {
        "passed": len(critical_errors) == 0,
        "case_id": data.get("case_id") or case_data.get("case_id"),
        "findings_count": len(findings),
        "evidence_count": len(ev_list),
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
    }
    return len(critical_errors) == 0, report


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking deterministic auditor for citation & fact verification outputs.")
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--task-md", type=Path, default=None)
    parser.add_argument("--inspection-json", type=Path, default=None)
    parser.add_argument("--index-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    input_dir = auto_discover_input_dir(args.input_dir, args.case_json)
    cands = [Path("/input/case.json"), Path("/app/input/case.json"), Path("./input/case.json"), Path.cwd() / "case.json"]
    if input_dir is not None:
        cands.insert(0, input_dir / "case.json")
    case_json = auto_discover_file(args.case_json, cands)
    if args.input_dir is None and case_json is not None:
        input_dir = case_json.parent
    inspection_json = auto_discover_file(
        args.inspection_json,
        [Path("/app/work/inspection.json"), Path("./work/inspection.json"), Path.cwd() / "work" / "inspection.json"],
    )
    index_json = auto_discover_file(
        args.index_json,
        ([inspection_json.parent / "source_index.json"] if inspection_json else [])
        + [Path("/app/work/source_index.json"), Path("./work/source_index.json"), Path.cwd() / "work" / "source_index.json"],
    )
    out_dir = default_out_dir(args.out_dir)

    ok, report = audit_output(case_json, out_dir, inspection_json, index_json)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
