#!/usr/bin/env python3
"""Non-deadlocking validator for challenge-c050aaed (Reading Annotations & Knowledge Distillation)."""

from __future__ import annotations
import argparse, json, re
from pathlib import Path
from typing import Any
from annotation_common import discover_case_json, discover_out_dir, discover_work_file, iter_visible_files, load_json_safe, norm_cmp, write_json

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed", "unable_to_determine"}
ALLOWED_NOTE_CATS = {"method", "claim", "empirical_finding", "limitation", "finding", "argument", "methodology_note", "critique", "open_doubt", "action_item", "question", "reusable_takeaway"}
ALLOWED_LINK_RELS = {"supports", "contradicts", "extends", "refines", "cites_context", "depends_on"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.I)
WEAK_LINK_RE = re.compile(r"^(?:same keyword|shared keyword|keyword overlap|related|similar|相关|关键词重合)[.。]?$", re.I)


def collect_corpus_strings(input_dir: Path | None, bundle_data: dict[str, Any] | None) -> str:
    chunks = [json.dumps(bundle_data, ensure_ascii=False)] if bundle_data else []
    if input_dir and input_dir.is_dir() and input_dir.resolve() != Path.cwd().resolve():
        for p in iter_visible_files(input_dir, recursive=True):
            if p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xfdf", ".bib"):
                try: chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError: pass
    return norm_cmp(" ".join(chunks))


def validate(case_json_path: Path | None, bundle_json_path: Path | None, out_dir: Path, input_dir: Path | None = None) -> dict[str, Any]:
    critical_errors, warnings, case_data = [], [], {}
    if case_json_path and case_json_path.exists():
        raw_c, cerr = load_json_safe(case_json_path)
        if cerr or not isinstance(raw_c, dict): warnings.append(f"Could not parse case.json: {cerr or 'non-object root'}")
        else: case_data = raw_c
    else: warnings.append("case.json not found; skipping strict case_id/contract comparison.")

    expected_case_id, contract = str(case_data.get("case_id", "") or "").strip(), case_data.get("output_contract", {})
    res, rerr = load_json_safe(out_dir / "result.json")
    if rerr: return {"valid": False, "critical_errors": [rerr], "errors": [rerr], "warnings": warnings}
    if not isinstance(res, dict): return {"valid": False, "critical_errors": ["result.json must be an object"], "errors": ["result.json must be an object"], "warnings": warnings}
    if expected_case_id and str(res.get("case_id", "")).strip() != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    missing_fields, missing_files = [], []
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    if spec.get("required", True): missing_files.append(str(spec["value"]))
                    else: warnings.append(f"Optional output_contract file missing: {spec['value']}")
            else:
                in_top = fname in res and res[fname] not in (None, "", [], {})
                in_nested = isinstance(res.get("result"), dict) and fname in res["result"]
                if not in_top and not in_nested: missing_fields.append(fname)
                elif not in_top and in_nested: warnings.append(f"output_contract field '{fname}' nested inside result.{fname}; consider mirroring top-level.")
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in res and not (isinstance(res.get("result"), dict) and fname in res["result"]):
                missing_fields.append(fname)
    critical_errors += [f"output_contract missing required field: {mf}" for mf in missing_fields] + [f"output_contract missing or empty file: {mf}" for mf in missing_files]

    if not any(bool(res.get(k)) for k in ("result", "deliverable", "structured_notes", "extracted_annotations")) and res.get("status") not in ("cannot_determine", "failed", "unable_to_determine"):
        critical_errors.append("Empty deliverable: result.json has no annotation distillation payload")
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        critical_errors.append("Output contains forbidden placeholder text")

    if (status := res.get("status")) not in ALLOWED_STATUS: warnings.append(f"Non-standard status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not str(res.get("status_reason", "")).strip(): warnings.append("status_reason is missing or empty")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    anns, ann_ids = body.get("extracted_annotations", []), set()
    if isinstance(anns, list):
        for i, a in enumerate(anns):
            if isinstance(a, dict):
                if aid := str(a.get("annotation_id", "")).strip(): ann_ids.add(aid)
                if not isinstance(a.get("page"), int) or a["page"] < 1: warnings.append(f"extracted_annotations[{i}] page must be integer >= 1")

    raw_b, _ = load_json_safe(bundle_json_path) if (bundle_json_path and bundle_json_path.exists()) else (None, None)
    bundle_data = raw_b if isinstance(raw_b, dict) else None
    if bundle_data and isinstance(anns, list):
        b_types, r_types = {a.get("annotation_type") for a in bundle_data.get("extracted_annotations", [])}, {a.get("annotation_type") for a in anns if isinstance(a, dict)}
        if len(b_types) > 1 and len(r_types) == 1: warnings.append("Annotation types appear flattened into a single category")

    notes, note_ids, note_rel_map = body.get("structured_notes", []), set(), {}
    if isinstance(notes, list):
        for i, n in enumerate(notes):
            if isinstance(n, dict):
                if nid := str(n.get("note_id", "")).strip():
                    note_ids.add(nid); note_rel_map[nid] = {str(rn.get("note_id", "")) for rn in n.get("related_notes", []) if isinstance(rn, dict) and rn.get("note_id")}
                if n.get("note_category") not in ALLOWED_NOTE_CATS: warnings.append(f"structured_notes[{i}] non-standard note_category {n.get('note_category')!r}")
                sids = n.get("source_annotation_ids", [])
                if not isinstance(sids, list) or not sids: warnings.append(f"structured_notes[{i}] missing source_annotation_ids backlinks")
                elif ann_ids and any(str(x) not in ann_ids for x in sids): warnings.append(f"structured_notes[{i}] references unknown annotation_id")

    for nid, rels in note_rel_map.items():
        for other in rels:
            if other not in note_ids: critical_errors.append(f"structured_notes {nid} has dangling related_notes target {other}")
            elif nid not in note_rel_map.get(other, set()): critical_errors.append(f"Asymmetric backlink: {nid} -> {other} missing reciprocal link in {other}.related_notes")
    for i, lk in enumerate(body.get("knowledge_links", []) if isinstance(body.get("knowledge_links"), list) else []):
        if isinstance(lk, dict):
            if lk.get("relation") not in ALLOWED_LINK_RELS: warnings.append(f"knowledge_links[{i}] non-standard relation {lk.get('relation')!r}")
            if note_ids and (lk.get("source_note_id") not in note_ids or lk.get("target_id") not in note_ids): critical_errors.append(f"knowledge_links[{i}] references dangling note_id")
            if len(rat := str(lk.get("link_rationale", "")).strip()) < 8 or WEAK_LINK_RE.match(rat): warnings.append(f"knowledge_links[{i}] link_rationale missing or bare keyword overlap")

    ridx = body.get("retrieval_index", {})
    if not isinstance(ridx, dict) or not any(ridx.get(k) for k in ("by_topic", "by_tag", "by_source")): warnings.append("result.retrieval_index should include non-empty lookup facets")
    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), bundle_data)
    if isinstance(ev_list := res.get("evidence", []), list) and corpus_norm:
        for i, ev in enumerate(ev_list):
            if isinstance(ev, dict) and (ex := str(ev.get("verbatim_excerpt", ""))).strip() and norm_cmp(ex) not in corpus_norm:
                warnings.append(f"evidence[{i}] verbatim_excerpt did not match local corpus verbatim")
    if bundle_data and (bundle_data.get("low_ocr_annotation_ids") or bundle_data.get("unanchored_annotation_ids")) and status == "success" and not res.get("uncertainties"):
        warnings.append("Low OCR or unanchored annotations detected; uncertainties should not be empty with status='success'")
    blocking_unc = {"low_ocr_confidence", "unanchored_quote", "numeric_anchor_mismatch", "encrypted_or_unreadable_source", "anchor_drift_or_paraphrase"}
    if status == "success":
        has_bad_ann = isinstance(anns, list) and any(isinstance(a, dict) and (a.get("anchor_verification") == "unanchored_quote" or (a.get("ocr_confidence") is not None and float(a["ocr_confidence"]) < 0.75)) for a in anns)
        has_bad_unc = isinstance(res.get("uncertainties"), list) and any(isinstance(u, dict) and u.get("issue_type") in blocking_unc for u in res["uncertainties"])
        has_bad_doc = isinstance(body.get("document_inventory"), list) and any(isinstance(d, dict) and d.get("read_status") in ("needs_ocr", "unreadable", "empty") for d in body["document_inventory"])
        if has_bad_ann or has_bad_unc or has_bad_doc:
            critical_errors.append("Dishonest status='success' while unanchored quotes, low-OCR annotations, or unreadable sources exist")
    return {"valid": len(critical_errors) == 0, "critical_errors": critical_errors, "errors": critical_errors, "warnings": warnings, "contract_summary": {"case_id_expected": expected_case_id, "case_id_actual": res.get("case_id"), "missing_contract_fields": missing_fields, "missing_contract_files": missing_files}}


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-deadlocking validator for annotation distillation result.json.")
    ap.add_argument("--case-json", default=""); ap.add_argument("--bundle-json", default=""); ap.add_argument("--out-dir", default=""); ap.add_argument("--input-dir", default=""); ap.add_argument("--out", default="")
    args = ap.parse_args()
    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    if not in_dir and case_path: in_dir = case_path.parent
    rep = validate(case_path, discover_work_file(args.bundle_json, "annotation_bundle.json"), discover_out_dir(args.out_dir), in_dir)
    if args.out: write_json(Path(args.out), rep)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
