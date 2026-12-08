#!/usr/bin/env python3
"""
Deterministic post-generation auditor for Citation & Fact Verification (challenge-cbe96f01).
Python 3.9+ stdlib-only. Catches contract gaps, placeholder text, fabricated quotes,
out-of-bounds locators, swapped metrics/citations, pending-review dishonesty,
category/severity mismatches, and vague recommendations.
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
VAGUE_REC_RE = re.compile(r"^(?:建议修改|请修改|建议核实|建议完善|建议补充|needs\s+revision|please\s+fix|check\s+this)\.?$", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
NUM_TOKEN_RE = re.compile(r"(?:\b[Nn]\s*=\s*\d+(?:\.\d+)?|\bp\s*[<=>]\s*0?\.\d+|[+-]?\b\d+(?:\.\d+)?\s*%|[+-]\d+(?:\.\d+)?\s*%|\b(?:SD|SEM)\b|\[\d+\])")
SUMMARY_CLEAN_RE = re.compile(r"\b(?:all\s+claims\s+supported|no\s+defects(?:\s+found)?|no\s+issues\s+found)\b", re.I)
SUMMARY_DEFECT_VERB_RE = re.compile(r"\b(?:detected|found|identified|flagged)\b", re.I)
SUMMARY_NEG_PREFIX_RE = re.compile(r"(?:\bno|\bwithout|\bzero|\bnone|\b0)\s+$", re.I)
SUMMARY_DEFECT_SPECS: list[tuple[str, re.Pattern[str], re.Pattern[str]]] = [
    ("retraction", re.compile(r"\bretract(?:ed|ion)\b|\bwithdrawn\b", re.I), re.compile(r"retract|withdraw", re.I)),
    ("erratum", re.compile(r"\berrat(?:um|a)\b|\bcorrigend(?:um|a)\b", re.I), re.compile(r"errat|corrigend", re.I)),
    ("negation_flip", re.compile(r"negation\s*(?:flip|mismatch|drift)|altered\s+negation", re.I), re.compile(r"negation_flip|negation", re.I)),
    ("dropped_condition", re.compile(r"dropped\s+(?:qualifying\s+)?condition|omitted\s+condition", re.I), re.compile(r"dropped_condition|qualifying.*condition|dropped.*condition|only\s+(?:at|in|when)|pH\s*<", re.I)),
    ("sign/metric_swap", re.compile(r"sign/metric\s*(?:swap|mismatch)", re.I), re.compile(r"direction_flip|statistical_metric_swap|sign\s+(?:flip|swap)|metric\s+swap|\b(?:SD|SEM|IQR|HR|OR|RR)\b", re.I)),
    ("sign_or_direction_flip", re.compile(r"(?<!/)\bsign\s*(?:swap|flip)|direction\s*flip|flipped\s+sign", re.I), re.compile(r"direction_flip|sign\s+(?:flip|swap)|flipped", re.I)),
    ("metric_swap", re.compile(r"(?<!sign/)\b(?:statistical\s+)?metric\s*(?:swap|mismatch)|\bSD\s*(?:vs|/)\s*SEM\b|\bHR\s*(?:vs|/)\s*OR\b", re.I), re.compile(r"statistical_metric_swap|metric\s+swap|\b(?:SD|SEM|IQR|HR|OR|RR)\b", re.I)),
    ("unit/value_swap", re.compile(r"unit/value\s*(?:swap|mismatch)", re.I), re.compile(r"unit_mismatch|numeric_value_mismatch|numeric_pct_mismatch|unit\s+(?:swap|mismatch)|value\s+(?:swap|mismatch)", re.I)),
    ("unit_mismatch", re.compile(r"\bunit\s*(?:swap|mismatch)(?!/)", re.I), re.compile(r"unit_mismatch|unit\s+(?:swap|mismatch)", re.I)),
    ("value_mismatch", re.compile(r"(?<!unit/)\b(?:numeric\s+)?value\s*(?:swap|mismatch)", re.I), re.compile(r"numeric_value_mismatch|numeric_pct_mismatch|value\s+(?:swap|mismatch)", re.I)),
    ("extrapolation_or_scope", re.compile(r"\bextrapolation\b|scope\s+inflation", re.I), re.compile(r"extrapolation|scope_inflation|scope|in\s+vitro|observational|causal|generaliz", re.I)),
    ("misattribution", re.compile(r"misattribution|author[- ]year\s+mismatch", re.I), re.compile(r"misattribution|author[- ]year|belongs\s+to|lists\s+year|year\s+\d{4}", re.I)),
    ("secondary_laundering", re.compile(r"(?:secondary\s+(?:citation\s+)?)?laundering", re.I), re.compile(r"laundering|secondary\s+(?:citation|review)", re.I)),
    ("preprint_misuse", re.compile(r"\bpreprint\b", re.I), re.compile(r"preprint|biorxiv|medrxiv|arxiv", re.I)),
    ("orphan_reference", re.compile(r"orphan\s+(?:missing\s+)?ref|missing\s+reference", re.I), re.compile(r"orphan|absent\s+from\s+the\s+bibliography|missing\s+ref", re.I)),
    ("cross_section_conflict", re.compile(r"\bN\s+mismatch|sample\s+size\s+(?:mismatch|contradiction)|cross[- ]section\s+conflict", re.I), re.compile(r"sample_size|N\s*=|n\s*=|cross[- ]section", re.I)),
]


def check_summary_consistency(res_obj: dict[str, Any], findings: list[Any], errors: list[str]) -> None:
    sum_val = res_obj.get("summary")
    if isinstance(sum_val, dict):
        summary_text = " ".join(str(v) for v in sum_val.values() if isinstance(v, str))
    elif isinstance(sum_val, str):
        summary_text = sum_val
    else:
        summary_text = ""
    if not summary_text.strip():
        return

    defect_findings = [
        f for f in findings
        if isinstance(f, dict) and f.get("category") != "passed" and f.get("verification_status") != "passed"
    ]
    defect_blob = "\n".join(
        " ".join([
            " ".join(str(x) for x in (f.get("parity_flags") or [])),
            str(f.get("conflict_type") or ""),
            str(f.get("facet") or ""),
            str(f.get("category") or ""),
            str(f.get("severity_rationale") or ""),
            str(f.get("claim_or_target") or ""),
            str(f.get("judgment_basis") or ""),
            str(f.get("recommendation") or ""),
        ])
        for f in defect_findings
    )

    if SUMMARY_CLEAN_RE.search(summary_text) and defect_findings:
        errors.append("SUMMARY_HIDES_FINDINGS: summary claims all supported/no defects while defect findings exist")
    elif SUMMARY_DEFECT_VERB_RE.search(summary_text) and not SUMMARY_CLEAN_RE.search(summary_text) and not defect_findings:
        errors.append("SUMMARY_CLAIMS_DEFECTS_WITHOUT_FINDINGS: summary claims defects but findings[] has no defect entries")

    missing_defs: list[str] = []
    for label, sum_pat, find_pat in SUMMARY_DEFECT_SPECS:
        matched_pos = False
        for m in sum_pat.finditer(summary_text):
            prefix = summary_text[max(0, m.start() - 16) : m.start()]
            if not SUMMARY_NEG_PREFIX_RE.search(prefix):
                matched_pos = True
                break
        if matched_pos and not find_pat.search(defect_blob):
            missing_defs.append(label)
    if missing_defs:
        errors.append(f"SUMMARY_UNENUMERATED_DEFECTS: summary claims {missing_defs} not enumerated in findings[]")


def norm_ws(text: str) -> str:
    if "\\u" in text:
        text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    return re.sub(r"\s+", " ", text).strip()


def expand_corpus_bracket_refs(text: str) -> set[int]:
    refs: set[int] = set()
    for spec in re.findall(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]", text or ""):
        for part in re.split(r"\s*,\s*", spec.strip()):
            if re.match(r"^\d+\s*[-–]\s*\d+$", part):
                a_s, b_s = re.split(r"\s*[-–]\s*", part)
                a, b = int(a_s), int(b_s)
                if 0 < a <= b and (b - a) <= 50:
                    refs.update(range(a, b + 1))
            elif part.isdigit():
                refs.add(int(part))
    return refs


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
        return False, {"passed": False, "valid": False, "errors": ["MISSING_RESULT_JSON"], "warnings": []}

    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {"passed": False, "valid": False, "errors": [f"INVALID_RESULT_JSON: {exc}"], "warnings": []}

    if not isinstance(data, dict):
        return False, {"passed": False, "valid": False, "errors": ["RESULT_JSON_NOT_OBJECT"], "warnings": []}

    if PLACEHOLDER_RE.search(json.dumps(data, ensure_ascii=False)):
        errors.append("PLACEHOLDER_TEXT_FORBIDDEN")

    check_contract(case_data, data, out_dir, errors)
    file_texts, page_texts, file_meta, insp = load_source_corpus(inspection_json, index_json)
    full_corpus = norm_ws("\n".join(file_texts.values()))
    corpus_ref_nums = expand_corpus_bracket_refs(full_corpus)

    status_obj = data.get("status")
    if not isinstance(status_obj, dict) or status_obj.get("code") not in VALID_STATUS_CODES:
        errors.append("INVALID_STATUS_OBJECT")
    else:
        if insp.get("has_incomplete_extraction") and status_obj.get("code") == "success":
            unc = data.get("uncertainties") or []
            if not unc:
                errors.append("DISHONEST_STATUS_ON_INCOMPLETE_INPUT: extraction had warnings/scanned PDFs but status=success with empty uncertainties")

    res_obj = data.get("result")
    if not isinstance(res_obj, dict):
        errors.append("RESULT_FIELD_NOT_OBJECT")
        res_obj = {}

    fc = res_obj.get("facet_coverage")
    if not isinstance(fc, dict):
        errors.append("MISSING_FACET_COVERAGE")
    else:
        missing_facets = sorted(REQUIRED_FACETS - set(fc.keys()))
        if missing_facets:
            errors.append(f"MISSING_REQUIRED_FACETS: {missing_facets}")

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
                errors.append(f"EVIDENCE_EXCERPT_NOT_FOUND[{eid or idx}]: {excerpt[:80]!r}")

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
        sev = f.get("severity")
        vstat = f.get("verification_status")
        if cat not in VALID_CATEGORIES:
            errors.append(f"INVALID_CATEGORY[{fid}]: {cat!r}")
        if sev not in VALID_SEVERITIES:
            errors.append(f"INVALID_SEVERITY[{fid}]: {sev!r}")
        if vstat not in VALID_VERIFY_STATUS:
            errors.append(f"INVALID_VERIFICATION_STATUS[{fid}]: {vstat!r}")
        if cat == "advisory" and sev == "critical":
            errors.append(f"ADVISORY_CANNOT_BE_CRITICAL[{fid}]")
        if not str(f.get("severity_rationale", "")).strip():
            errors.append(f"MISSING_SEVERITY_RATIONALE[{fid}]")

        rec = str(f.get("recommendation", "")).strip()
        if cat != "passed" and (len(rec) < 8 or VAGUE_REC_RE.match(rec)):
            errors.append(f"VAGUE_OR_EMPTY_RECOMMENDATION[{fid}]: {rec!r}")

        if f.get("facet") == "citation_support":
            verdict = f.get("citation_support_verdict")
            if verdict not in VALID_VERDICTS:
                errors.append(f"INVALID_CITATION_VERDICT[{fid}]: {verdict!r}")
            if verdict == "unable_to_determine" and vstat != "pending_review":
                errors.append(f"UNVERIFIED_CLAIM_NOT_MARKED_PENDING[{fid}]")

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
                    errors.append(f"PAGE_OUT_OF_RANGE[{fid}]: page={page} > max_pages={file_meta[sfile]['max_pages']}")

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
                for tok in NUM_TOKEN_RE.findall(quote):
                    if norm_ws(tok) not in target_text and norm_ws(tok) not in full_corpus:
                        errors.append(f"SWAPPED_METRIC_OR_CITATION[{fid}]: {tok!r}")
        if full_corpus:
            claim_str = str(f.get("claim_or_target", ""))
            for cref in re.findall(r"\[(\d+)\]", claim_str):
                if int(cref) not in corpus_ref_nums and f"[{cref}]" not in full_corpus:
                    errors.append(f"FABRICATED_CITATION_REF[{fid}]: '[{cref}]' not in source")

        if cat != "passed" and not str(f.get("judgment_basis", "")).strip():
            errors.append(f"MISSING_JUDGMENT_BASIS[{fid}]")

        f_eids = f.get("evidence_ids") or []
        if isinstance(f_eids, list):
            for eid in f_eids:
                if ev_ids and eid not in ev_ids:
                    errors.append(f"DANGLING_EVIDENCE_ID[{fid}]: {eid!r}")

    if not findings and not (res_obj.get("pending_review_items") or res_obj.get("unchecked_items")):
        warnings.append("NO_FINDINGS_OR_UNCHECKED_ITEMS")

    check_summary_consistency(res_obj, findings, errors)

    ok = len(errors) == 0
    report = {
        "passed": ok,
        "valid": ok,
        "case_id": data.get("case_id"),
        "findings_count": len(findings),
        "evidence_count": len(ev_list),
        "errors": errors,
        "warnings": warnings,
    }
    return ok, report


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic auditor for citation & fact verification outputs.")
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
