#!/usr/bin/env python3
"""
10-point deterministic validator for product-arena-06-6d8cf72b (Reading 10: Structured Literature Notes).
Checks case_id, output_contract, section order alignment, prerequisite conditions,
verbatim provenance grounding, honest unreadable/OCR status, and anti-placeholder rules.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "unreadable", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def validate(case_json_path: Path, parsed_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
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

    # 4. Load parsed_paper.json provenance index
    doc_has_pdf: dict[str, bool] = {}
    doc_corpus: dict[str, str] = {}
    encrypted_docs: list[str] = []
    ocr_docs: list[str] = []
    expected_headings: list[str] = []
    if parsed_json_path and parsed_json_path.exists():
        pdata = json.loads(parsed_json_path.read_text(encoding="utf-8"))
        for d in pdata.get("documents", []):
            sid = d["source_id"]
            doc_has_pdf[sid] = bool(d.get("has_pdf_pages", False))
            doc_corpus[sid] = norm_cmp(" ".join(b.get("text", "") for b in d.get("blocks", [])))
            if d.get("encrypted"):
                encrypted_docs.append(sid)
            if d.get("needs_ocr_pages"):
                ocr_docs.append(sid)
        expected_headings = [norm_cmp(h.get("heading", "")) for h in pdata.get("headings", []) if h.get("heading")]

    # 5. Unreadable/OCR honesty gate
    uncertainties = res.get("uncertainties", [])
    if not isinstance(uncertainties, list):
        errors.append("uncertainties must be a list")
        uncertainties = []
    if encrypted_docs and status == "success":
        errors.append(f"Encrypted source {encrypted_docs} cannot produce status='success'")
    if ocr_docs and status == "success" and not uncertainties:
        errors.append(f"Source has OCR-required pages {ocr_docs} but status='success' with empty uncertainties")

    result_obj = res.get("result", {})
    if not isinstance(result_obj, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    # 6. Paper card completeness
    pc = result_obj.get("paper_card", {})
    for req in ("title", "research_question", "data_and_corpus", "method_and_conditions", "key_findings", "limitations_and_boundaries", "not_reported"):
        if req not in pc:
            errors.append(f"paper_card missing required field '{req}'")

    # 7. Section alignment & monotonic order_index
    secs = result_obj.get("section_summaries", [])
    if status in ("success", "partial") and not secs:
        errors.append("section_summaries cannot be empty when status is success/partial")
    last_ord = 0
    sec_headings_norm: list[str] = []
    for idx, ss in enumerate(secs):
        ord_i = ss.get("order_index", 0)
        if not isinstance(ord_i, int) or ord_i <= last_ord:
            errors.append(f"section_summaries[{idx}] order_index {ord_i!r} is not strictly increasing")
        last_ord = ord_i if isinstance(ord_i, int) else last_ord
        if not str(ss.get("conditions_and_prerequisites", "")).strip():
            errors.append(f"section_summaries[{idx}] missing conditions_and_prerequisites")
        sec_headings_norm.append(norm_cmp(ss.get("heading", "")))

    if expected_headings and sec_headings_norm:
        # Check relative order of matched headings
        matched_positions = [expected_headings.index(h) for h in sec_headings_norm if h in expected_headings]
        if matched_positions != sorted(matched_positions):
            errors.append("section_summaries order diverges from paper's native heading sequence")

    # 8. Knowledge items verification_mode & anchor checks
    kis = result_obj.get("knowledge_items", [])
    for idx, ki in enumerate(kis):
        if ki.get("verification_mode") not in ("machine_verifiable", "human_review_required"):
            errors.append(f"knowledge_items[{idx}] invalid verification_mode")
        if not str(ki.get("conditions", "")).strip():
            errors.append(f"knowledge_items[{idx}] missing conditions")

    # 9. Provenance grounding check
    def check_anchor(anc: dict[str, Any], ctx: str) -> None:
        sid = str(anc.get("source_id", ""))
        pid = str(anc.get("paragraph_id", ""))
        exc = str(anc.get("verbatim_excerpt", ""))
        pg = anc.get("page")
        if not sid or not pid or not exc.strip():
            errors.append(f"{ctx} missing source_id, paragraph_id, or verbatim_excerpt")
            return
        if doc_corpus:
            if sid not in doc_corpus:
                errors.append(f"{ctx} references unknown source_id {sid!r}")
                return
            if not doc_has_pdf.get(sid, False) and pg is not None:
                errors.append(f"{ctx} fabricated page={pg!r} for non-PDF source {sid!r}")
            ex_n = norm_cmp(exc)
            if len(ex_n) >= 8 and ex_n not in doc_corpus[sid]:
                errors.append(f"{ctx} verbatim_excerpt not found in {sid!r}: {exc[:60]!r}")

    for idx, ss in enumerate(secs):
        check_anchor(ss.get("provenance_anchor", {}), f"section_summaries[{idx}].provenance_anchor")
    for idx, ki in enumerate(kis):
        check_anchor(ki.get("provenance_anchor", {}), f"knowledge_items[{idx}].provenance_anchor")

    # 10. Top-level evidence check
    evs = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evs, list) or len(evs) == 0):
        errors.append("evidence must be non-empty when status is success/partial")
    for idx, ev in enumerate(evs if isinstance(evs, list) else []):
        if isinstance(ev, dict):
            check_anchor(ev, f"evidence[{idx}]")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Reading 10 Structured Literature Notes output.")
    parser.add_argument("--case-json", type=Path, required=True)
    parser.add_argument("--parsed-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    report = validate(args.case_json, args.parsed_json, args.out_dir)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
