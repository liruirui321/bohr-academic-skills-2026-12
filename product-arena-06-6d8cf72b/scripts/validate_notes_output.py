#!/usr/bin/env python3
"""
Zero-deadlock validator for product-arena-06-6d8cf72b (Reading 10: Structured Literature Notes).

Fatal errors (exit 1) ONLY on:
  1. Missing or invalid JSON in result.json
  2. Wrong case_id when case.json provides a non-empty case_id
  3. Empty deliverable / empty result payload
  4. Missing or empty file explicitly required by output_contract
  5. Forbidden placeholder stubs (TODO/TBD/FIXME/lorem ipsum/placeholder)

Section order divergence, missing prerequisite fields, fabricated page on non-PDF,
ungrounded verbatim_excerpt, ungrounded numeric values, and OCR/encrypted status checks
emit warnings (exit 0).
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


def discover_case_json(explicit: str = "") -> Path | None:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")])
    for c in cands:
        if c.exists() and c.is_file():
            return c
    return None


def discover_out_dir(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit)
    for c in (Path("/app/output"), Path("output"), Path(".")):
        if (c / "result.json").exists():
            return c
    return Path("/app/output") if Path("/app").exists() else Path("output")


def validate(case_json_path: Path | None, parsed_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"Could not parse case.json ({exc}); skipping case_id/contract check")
    else:
        warnings.append("case.json not found; running schema-flexible validation")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict) or not res:
        return {"valid": False, "errors": ["result.json must be a non-empty JSON object"], "warnings": warnings}

    # 1. Fatal: case_id
    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. Fatal: placeholder check
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    # 3. Fatal: empty deliverable
    result_obj = res.get("result")
    deliv_obj = res.get("deliverable")
    body_nonempty = bool(result_obj) if isinstance(result_obj, (dict, list, str)) else False
    deliv_nonempty = bool(deliv_obj) if isinstance(deliv_obj, (dict, list, str)) else False
    other_payload = any(
        bool(v) for k, v in res.items()
        if k not in ("case_id", "status", "status_reason", "uncertainties", "evidence", "result", "deliverable")
    )
    if not body_nonempty and not deliv_nonempty and not other_payload:
        errors.append("Empty deliverable: result.json has no substantive 'result' or 'deliverable' payload")

    # 4. output_contract required files (fatal) & fields (warning)
    result_dict = result_obj if isinstance(result_obj, dict) else {}
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing or empty file: {spec['value']}")
                elif fname not in res and fname not in result_dict:
                    warnings.append(f"output_contract field '{fname}' missing")
            elif fname not in res and fname not in result_dict:
                warnings.append(f"output_contract field '{fname}' recommended")

    # --- Non-fatal warnings below ---
    for rk in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if rk not in res:
            warnings.append(f"Missing recommended top-level field '{rk}'")
    status = res.get("status")
    if status is not None and status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")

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

    uncertainties = res.get("uncertainties", [])
    if encrypted_docs and status == "success":
        warnings.append(f"Encrypted source {encrypted_docs} should not produce status='success'")
    if ocr_docs and status == "success" and not uncertainties:
        warnings.append(f"Source has OCR-required pages {ocr_docs} but empty uncertainties")

    pc = result_dict.get("paper_card", {})
    if isinstance(pc, dict) and result_dict:
        for req in ("title", "research_question", "data_and_corpus", "method_and_conditions", "key_findings", "limitations_and_boundaries", "not_reported"):
            if req not in pc:
                warnings.append(f"paper_card missing '{req}'")

    secs = result_dict.get("section_summaries", [])
    last_ord = 0
    sec_headings_norm: list[str] = []
    if isinstance(secs, list):
        for idx, ss in enumerate(secs):
            if not isinstance(ss, dict):
                continue
            ord_i = ss.get("order_index", 0)
            if not isinstance(ord_i, int) or ord_i <= last_ord:
                warnings.append(f"section_summaries[{idx}] order_index {ord_i!r} not strictly increasing")
            last_ord = ord_i if isinstance(ord_i, int) else last_ord
            if not str(ss.get("conditions_and_prerequisites", "")).strip():
                warnings.append(f"section_summaries[{idx}] missing conditions_and_prerequisites")
            sec_headings_norm.append(norm_cmp(ss.get("heading", "")))

    if expected_headings and sec_headings_norm:
        matched_positions = [expected_headings.index(h) for h in sec_headings_norm if h in expected_headings]
        if matched_positions != sorted(matched_positions):
            warnings.append("section_summaries order diverges from paper's native heading sequence")

    kis = result_dict.get("knowledge_items", [])
    if isinstance(kis, list):
        for idx, ki in enumerate(kis):
            if isinstance(ki, dict):
                if ki.get("verification_mode") not in ("machine_verifiable", "human_review_required"):
                    warnings.append(f"knowledge_items[{idx}] non-standard verification_mode")
                if not str(ki.get("conditions", "")).strip():
                    warnings.append(f"knowledge_items[{idx}] missing conditions")

    def check_anchor(anc: Any, ctx: str) -> None:
        if not isinstance(anc, dict):
            return
        sid = str(anc.get("source_id", ""))
        pid = str(anc.get("paragraph_id", ""))
        exc = str(anc.get("verbatim_excerpt", ""))
        pg = anc.get("page")
        if not sid or not pid or not exc.strip():
            warnings.append(f"{ctx} missing source_id, paragraph_id, or verbatim_excerpt")
            return
        if doc_corpus and sid in doc_corpus:
            if not doc_has_pdf.get(sid, False) and pg is not None:
                warnings.append(f"{ctx} has page={pg!r} for non-PDF source {sid!r}")
            ex_n = norm_cmp(exc)
            if len(ex_n) >= 8 and ex_n not in doc_corpus[sid]:
                warnings.append(f"{ctx} verbatim_excerpt not verbatim-matched in {sid!r}")

    if isinstance(secs, list):
        for idx, ss in enumerate(secs):
            if isinstance(ss, dict):
                check_anchor(ss.get("provenance_anchor"), f"section_summaries[{idx}].provenance_anchor")
    if isinstance(kis, list):
        for idx, ki in enumerate(kis):
            if isinstance(ki, dict):
                check_anchor(ki.get("provenance_anchor"), f"knowledge_items[{idx}].provenance_anchor")
    krs = result_dict.get("key_results_with_verbatim_numbers", [])
    if isinstance(krs, list):
        for idx, kr in enumerate(krs):
            if isinstance(kr, dict):
                anc = kr.get("provenance_anchor")
                check_anchor(anc, f"key_results_with_verbatim_numbers[{idx}].provenance_anchor")
                if isinstance(anc, dict) and doc_corpus and anc.get("source_id") in doc_corpus:
                    corpus_txt = doc_corpus[str(anc["source_id"])]
                    for nt in kr.get("numbers_units") or []:
                        for num in re.findall(r"-?\d+(?:\.\d+)?", str(nt)):
                            if num not in corpus_txt:
                                warnings.append(f"key_results_with_verbatim_numbers[{idx}] ungrounded number {num!r}")
    lims = result_dict.get("assumptions_and_limitations", [])
    if isinstance(lims, list):
        for idx, lim in enumerate(lims):
            if isinstance(lim, dict):
                check_anchor(lim.get("provenance_anchor"), f"assumptions_and_limitations[{idx}].provenance_anchor")
    evs = res.get("evidence", [])
    if isinstance(evs, list):
        for idx, ev in enumerate(evs):
            check_anchor(ev, f"evidence[{idx}]")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Reading 10 Structured Literature Notes output.")
    parser.add_argument("--case-json", type=str, default="")
    parser.add_argument("--parsed-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=str, default="")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    case_path = discover_case_json(args.case_json)
    out_dir = discover_out_dir(args.out_dir)
    report = validate(case_path, args.parsed_json, out_dir)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
