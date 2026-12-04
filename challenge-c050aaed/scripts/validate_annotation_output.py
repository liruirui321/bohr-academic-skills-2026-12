#!/usr/bin/env python3
"""
10-point deterministic validator for challenge-c050aaed (Reading Annotation & Knowledge Distillation).

Checks case_id, output_contract, anchor integrity (page >= 1, source_file, version_tag,
sha256_prefix, annotation_type, color_or_tag preservation), note-to-annotation backlink
conservation, explainable knowledge link enforcement (rejecting keyword-only edges),
grounded verbatim excerpts, low-OCR uncertainty honesty, and placeholder bans.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
ALLOWED_ANN_TYPES = {"highlight", "underline", "margin_note", "handwritten_ocr", "web_clip", "inline_comment"}
ALLOWED_NOTE_CATS = {"question", "method", "finding", "reusable_takeaway", "open_doubt"}
ALLOWED_LINK_RELS = {"supports", "contradicts", "extends", "uses_method", "same_dataset", "pending_verification"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
WEAK_LINK_RE = re.compile(r"^(?:shared keyword|keyword overlap|same term|similar word)s?\.?$", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, bundle_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if bundle_data:
        chunks.append(json.dumps(bundle_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xfdf"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    bundle_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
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
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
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

    # 3. Placeholder ban
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains forbidden placeholder text")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    bundle_data: dict[str, Any] | None = None
    if bundle_json_path and bundle_json_path.exists():
        bundle_data = json.loads(bundle_json_path.read_text(encoding="utf-8"))

    # 4. Extracted annotations anchor & type/color preservation
    anns = body.get("extracted_annotations", [])
    ann_ids: set[str] = set()
    if not isinstance(anns, list) or not anns:
        errors.append("result.extracted_annotations must be a non-empty array")
    else:
        for i, a in enumerate(anns):
            if not isinstance(a, dict):
                errors.append(f"extracted_annotations[{i}] must be an object")
                continue
            aid = str(a.get("annotation_id", "")).strip()
            if not aid:
                errors.append(f"extracted_annotations[{i}] missing annotation_id")
            else:
                ann_ids.add(aid)
            if not isinstance(a.get("page"), int) or a["page"] < 1:
                errors.append(f"extracted_annotations[{i}] page must be >= 1")
            if a.get("annotation_type") not in ALLOWED_ANN_TYPES:
                errors.append(f"extracted_annotations[{i}] invalid annotation_type {a.get('annotation_type')!r}")
            for req in ("source_file", "sha256_prefix", "version_tag", "anchor_locator", "color_or_tag"):
                if not str(a.get(req, "")).strip():
                    errors.append(f"extracted_annotations[{i}] missing '{req}'")

        if bundle_data:
            b_types = {x.get("annotation_type") for x in bundle_data.get("extracted_annotations", []) if x.get("annotation_type")}
            r_types = {x.get("annotation_type") for x in anns if isinstance(x, dict) and x.get("annotation_type")}
            if len(b_types) > 1 and len(r_types) == 1:
                errors.append("Annotation types were flattened into a single category")

    # 5. Structured notes backlink conservation
    notes = body.get("structured_notes", [])
    note_ids: set[str] = set()
    if not isinstance(notes, list) or not notes:
        errors.append("result.structured_notes must be a non-empty array")
    else:
        for i, n in enumerate(notes):
            if not isinstance(n, dict):
                errors.append(f"structured_notes[{i}] must be an object")
                continue
            nid = str(n.get("note_id", "")).strip()
            if nid:
                note_ids.add(nid)
            if n.get("note_category") not in ALLOWED_NOTE_CATS:
                errors.append(f"structured_notes[{i}] invalid note_category {n.get('note_category')!r}")
            sids = n.get("source_annotation_ids", [])
            if not isinstance(sids, list) or not sids:
                errors.append(f"structured_notes[{i}] missing source_annotation_ids backlinks")
            elif ann_ids and any(str(x) not in ann_ids for x in sids):
                errors.append(f"structured_notes[{i}] references unknown annotation_id")
            if not str(n.get("summary", "")).strip() or not str(n.get("verbatim_excerpt", "")).strip():
                errors.append(f"structured_notes[{i}] missing summary or verbatim_excerpt")

    # 6. Explainable knowledge links (reject bare keyword overlap)
    links = body.get("knowledge_links", [])
    if isinstance(links, list):
        for i, lk in enumerate(links):
            if not isinstance(lk, dict):
                errors.append(f"knowledge_links[{i}] must be an object")
                continue
            if lk.get("relation") not in ALLOWED_LINK_RELS:
                errors.append(f"knowledge_links[{i}] invalid relation {lk.get('relation')!r}")
            rat = str(lk.get("link_rationale", "")).strip()
            if len(rat) < 8 or WEAK_LINK_RE.match(rat):
                errors.append(f"knowledge_links[{i}] link_rationale missing or bare keyword overlap")
            if not str(lk.get("evidence_span", "")).strip():
                errors.append(f"knowledge_links[{i}] missing evidence_span")

    # 7. Retrieval index presence
    ridx = body.get("retrieval_index", {})
    if not isinstance(ridx, dict) or not any(ridx.get(k) for k in ("by_topic", "by_tag", "by_source")):
        errors.append("result.retrieval_index must include non-empty lookup facets (by_topic/by_tag/by_source)")

    # 8. Evidence grounding
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, bundle_data)
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or not evidence):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    if isinstance(evidence, list):
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{i}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{i}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{i}] verbatim_excerpt not grounded in local corpus")

    # 9. Low-OCR confidence honesty
    if bundle_data and bundle_data.get("low_ocr_annotation_ids"):
        if status == "success" and not res.get("uncertainties"):
            errors.append("Low OCR confidence annotations detected; uncertainties cannot be empty with status='success'")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate reading annotation distillation result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--bundle-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.bundle_json) if args.bundle_json else None,
        Path(args.out_dir),
        Path(args.input_dir) if args.input_dir else None,
    )
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
