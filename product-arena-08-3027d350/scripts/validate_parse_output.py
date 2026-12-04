#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for product-arena-08-3027d350 (Reading 01).
Checks result.json, output_contract compliance, verbatim source grounding,
page bounds, unreadable/OCR honesty, table consistency, and anti-fabrication rules.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "unreadable", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")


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

    # 1. case_id exact match
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract required files / fields
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            ftype = spec.get("type")
            fval = spec.get("value")
            if ftype == "path" and fval:
                target_file = out_dir / str(fval)
                if not target_file.exists() or target_file.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {fval}")
            elif field_name not in res and field_name not in res.get("result", {}):
                errors.append(f"output_contract missing required field: {field_name}")

    # 3. Top-level contract fields & status enum
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder check across serialized output
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text (TODO/TBD/placeholder/lorem ipsum)")

    # 5. Load parsed_document provenance index if supplied
    doc_pages: dict[str, int] = {}
    doc_corpus_norm: dict[str, str] = {}
    doc_blocks_map: dict[str, dict[str, str]] = {}
    unreadable_flag_pages: list[tuple[str, int]] = []
    encrypted_docs: list[str] = []

    if parsed_json_path and parsed_json_path.exists():
        pdata = json.loads(parsed_json_path.read_text(encoding="utf-8"))
        for doc in pdata.get("documents", []):
            did = doc.get("source_document_id", "")
            doc_pages[did] = int(doc.get("page_count", 0))
            if doc.get("encrypted"):
                encrypted_docs.append(did)
            for pg in doc.get("unreadable_pages", []):
                unreadable_flag_pages.append((did, int(pg)))
            bmap: dict[str, str] = {}
            all_texts: list[str] = []
            for blk in doc.get("blocks", []):
                bid = blk.get("block_id", "")
                btxt = blk.get("text", "")
                bmap[bid] = btxt
                all_texts.append(btxt)
            doc_blocks_map[did] = bmap
            doc_corpus_norm[did] = norm_cmp(" ".join(all_texts))

    # 6. Evidence grounding & page bounds
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be a non-empty list when status is 'success' or 'partial'")

    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{idx}] must be an object")
                continue
            did = str(ev.get("source_document_id", ""))
            pg = ev.get("page")
            bid = str(ev.get("block_id", ""))
            excerpt = str(ev.get("verbatim_excerpt", ""))
            if not did or not bid or not excerpt.strip():
                errors.append(f"evidence[{idx}] missing source_document_id, block_id, or verbatim_excerpt")
                continue
            if not isinstance(pg, int) or pg < 1:
                errors.append(f"evidence[{idx}] has invalid page {pg!r} (must be 1-indexed int)")
                continue
            if doc_pages:
                if did not in doc_pages:
                    errors.append(f"evidence[{idx}] references unknown source_document_id {did!r}")
                else:
                    if pg > max(1, doc_pages[did]):
                        errors.append(f"evidence[{idx}] page {pg} exceeds {did} page_count {doc_pages[did]}")
                    ex_norm = norm_cmp(excerpt)
                    if len(ex_norm) >= 8 and ex_norm not in doc_corpus_norm.get(did, ""):
                        errors.append(
                            f"evidence[{idx}] verbatim_excerpt not found in parsed source {did!r}: {excerpt[:80]!r}"
                        )

    # 7. Unreadable / encrypted honesty gate
    uncertainties = res.get("uncertainties", [])
    if not isinstance(uncertainties, list):
        errors.append("uncertainties must be a list")
        uncertainties = []

    if encrypted_docs and status == "success":
        errors.append(f"Encrypted source document(s) {encrypted_docs} cannot yield status='success'")
    if unreadable_flag_pages and status == "success" and len(uncertainties) == 0:
        errors.append(
            f"Source has unreadable/OCR-required pages {unreadable_flag_pages} but status='success' with empty uncertainties"
        )

    # 8. Reading order & structural result check
    result_obj = res.get("result", {})
    if isinstance(result_obj, dict) and status in ("success", "partial"):
        blocks_out = result_obj.get("reading_order_blocks", [])
        if not blocks_out and not result_obj.get("answers"):
            errors.append("result must include non-empty reading_order_blocks or answers")
        seen_bids: set[str] = set()
        for b in blocks_out if isinstance(blocks_out, list) else []:
            bid = b.get("block_id")
            if bid in seen_bids:
                errors.append(f"Duplicate block_id in reading_order_blocks: {bid}")
            if bid:
                seen_bids.add(bid)
            if CID_PUA_RE.search(str(b.get("text", ""))):
                has_sym_unc = any(u.get("issue_type") == "symbol_encoding_uncertainty" for u in uncertainties if isinstance(u, dict))
                if not has_sym_unc:
                    errors.append(f"Block {bid} contains CID/PUA replacement glyphs without symbol_encoding_uncertainty in uncertainties")

    # 9. Table structural consistency
    for tbl in result_obj.get("tables", []) if isinstance(result_obj, dict) else []:
        rows = tbl.get("rows", [])
        if not rows or not isinstance(rows, list):
            errors.append(f"Table {tbl.get('table_id')} has empty rows")
            continue
        widths = {len(r) for r in rows if isinstance(r, list)}
        if len(widths) > 1 and not tbl.get("merged_cell_warning"):
            errors.append(f"Table {tbl.get('table_id')} has ragged column widths {widths} without merged_cell_warning=true")

    # 10. Anti-garbled symbol check on answers/evidence
    for ev in evidence if isinstance(evidence, list) else []:
        if CID_PUA_RE.search(str(ev.get("verbatim_excerpt", ""))):
            warnings.append(f"Evidence {ev.get('element_id')} excerpt contains replacement/CID glyph")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Reading 01 PDF parsing result bundle.")
    parser.add_argument("--case-json", type=Path, required=True)
    parser.add_argument("--parsed-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    report = validate(args.case_json, args.parsed_json, args.out_dir)
    out_txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(out_txt, encoding="utf-8")
    print(out_txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
