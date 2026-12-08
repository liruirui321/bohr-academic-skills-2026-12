#!/usr/bin/env python3
"""
Non-deadlocking V3 validator for challenge-c050aaed (Reading Annotations & Knowledge Distillation).

Critical errors (exit 1) ONLY on:
  - missing/invalid result.json
  - empty deliverable / annotation payload
  - case_id mismatch when present in live case.json
  - unreplaced template placeholders
  - missing required output_contract fields/files

All anchor/backlink/type-flattening/link-rationale/OCR checks emit `warnings[]` (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed", "unable_to_determine"}
ALLOWED_NOTE_CATS = {
    "method",
    "claim",
    "empirical_finding",
    "limitation",
    "finding",
    "argument",
    "methodology_note",
    "critique",
    "open_doubt",
    "action_item",
    "question",
    "reusable_takeaway",
}
ALLOWED_LINK_RELS = {"supports", "contradicts", "extends", "refines", "cites_context", "depends_on"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.I)
WEAK_LINK_RE = re.compile(r"^(?:same keyword|shared keyword|keyword overlap|related|similar|相关|关键词重合)[.。]?$", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: str, input_dir: Path | None) -> Path | None:
    if explicit and Path(explicit).exists():
        return Path(explicit)
    for d in [x for x in (input_dir, Path("/input"), Path("/app/input"), Path.cwd() / "input", Path.cwd()) if x and x.exists()]:
        for name in ("case.json", "input.json"):
            if (d / name).exists():
                return d / name
    return None


def collect_corpus_strings(input_dir: Path | None, bundle_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if bundle_data:
        chunks.append(json.dumps(bundle_data, ensure_ascii=False))
    if input_dir and input_dir.exists() and input_dir.resolve() != Path.cwd().resolve():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xfdf"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path | None,
    bundle_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"Could not parse case.json: {exc}")
    else:
        warnings.append("case.json not found; skipping strict case_id/contract comparison.")

    expected_case_id = str(case_data.get("case_id", "") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        return {"valid": False, "critical_errors": [f"Missing required {result_path}"], "errors": [f"Missing required {result_path}"], "warnings": warnings}

    try:
        res = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "critical_errors": [f"Invalid JSON in result.json: {exc}"], "errors": [f"Invalid JSON in result.json: {exc}"], "warnings": warnings}

    if not isinstance(res, dict):
        return {"valid": False, "critical_errors": ["result.json must be an object"], "errors": ["result.json must be an object"], "warnings": warnings}

    if expected_case_id and str(res.get("case_id", "")).strip() != expected_case_id:
        critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    missing_fields: list[str] = []
    missing_files: list[str] = []
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    if spec.get("required", True):
                        missing_files.append(str(spec["value"]))
                    else:
                        warnings.append(f"Optional output_contract file missing: {spec['value']}")
            else:
                in_top = fname in res and res[fname] not in (None, "", [], {})
                in_nested = isinstance(res.get("result"), dict) and fname in res["result"]
                if not in_top and not in_nested:
                    missing_fields.append(fname)
                elif not in_top and in_nested:
                    warnings.append(f"output_contract field '{fname}' nested inside result.{fname}; consider mirroring top-level.")
    elif isinstance(contract, list):
        for fname in contract:
            if isinstance(fname, str) and fname not in res and not (isinstance(res.get("result"), dict) and fname in res["result"]):
                missing_fields.append(fname)

    for mf in missing_fields:
        critical_errors.append(f"output_contract missing required field: {mf}")
    for mfile in missing_files:
        critical_errors.append(f"output_contract missing or empty file: {mfile}")

    has_payload = any(bool(res.get(k)) for k in ("result", "deliverable", "structured_notes", "extracted_annotations"))
    if not has_payload and res.get("status") not in ("cannot_determine", "failed", "unable_to_determine"):
        critical_errors.append("Empty deliverable: result.json has no annotation distillation payload")

    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        critical_errors.append("Output contains forbidden placeholder text")

    # Advisory diagnostics (warnings only)
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")
    if not isinstance(res.get("status_reason"), str) or not str(res.get("status_reason", "")).strip():
        warnings.append("status_reason is missing or empty")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    anns = body.get("extracted_annotations", [])
    ann_ids: set[str] = set()
    if isinstance(anns, list):
        for i, a in enumerate(anns):
            if isinstance(a, dict):
                aid = str(a.get("annotation_id", "")).strip()
                if aid:
                    ann_ids.add(aid)
                if not isinstance(a.get("page"), int) or a["page"] < 1:
                    warnings.append(f"extracted_annotations[{i}] page must be integer >= 1")

    bundle_data: dict[str, Any] | None = None
    if bundle_json_path and bundle_json_path.exists():
        try:
            bundle_data = json.loads(bundle_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    if bundle_data and isinstance(anns, list):
        b_types = {a.get("annotation_type") for a in bundle_data.get("extracted_annotations", [])}
        r_types = {a.get("annotation_type") for a in anns if isinstance(a, dict)}
        if len(b_types) > 1 and len(r_types) == 1:
            warnings.append("Annotation types appear flattened into a single category")

    notes = body.get("structured_notes", [])
    note_ids: set[str] = set()
    note_rel_map: dict[str, set[str]] = {}
    if isinstance(notes, list):
        for i, n in enumerate(notes):
            if isinstance(n, dict):
                nid = str(n.get("note_id", "")).strip()
                if nid:
                    note_ids.add(nid)
                    note_rel_map[nid] = {
                        str(rn.get("note_id", ""))
                        for rn in n.get("related_notes", [])
                        if isinstance(rn, dict) and rn.get("note_id")
                    }
                if n.get("note_category") not in ALLOWED_NOTE_CATS:
                    warnings.append(f"structured_notes[{i}] non-standard note_category {n.get('note_category')!r}")
                sids = n.get("source_annotation_ids", [])
                if not isinstance(sids, list) or not sids:
                    warnings.append(f"structured_notes[{i}] missing source_annotation_ids backlinks")
                elif ann_ids and any(str(x) not in ann_ids for x in sids):
                    warnings.append(f"structured_notes[{i}] references unknown annotation_id")

    for nid, rels in note_rel_map.items():
        for other in rels:
            if other not in note_ids:
                critical_errors.append(f"structured_notes {nid} has dangling related_notes target {other}")
            elif nid not in note_rel_map.get(other, set()):
                critical_errors.append(f"Asymmetric backlink: {nid} -> {other} missing reciprocal link in {other}.related_notes")

    links = body.get("knowledge_links", [])
    if isinstance(links, list):
        for i, lk in enumerate(links):
            if isinstance(lk, dict):
                if lk.get("relation") not in ALLOWED_LINK_RELS:
                    warnings.append(f"knowledge_links[{i}] non-standard relation {lk.get('relation')!r}")
                if note_ids and (lk.get("source_note_id") not in note_ids or lk.get("target_id") not in note_ids):
                    critical_errors.append(f"knowledge_links[{i}] references dangling note_id")
                rat = str(lk.get("link_rationale", "")).strip()
                if len(rat) < 8 or WEAK_LINK_RE.match(rat):
                    warnings.append(f"knowledge_links[{i}] link_rationale missing or bare keyword overlap")

    ridx = body.get("retrieval_index", {})
    if not isinstance(ridx, dict) or not any(ridx.get(k) for k in ("by_topic", "by_tag", "by_source")):
        warnings.append("result.retrieval_index should include non-empty lookup facets")

    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), bundle_data)
    evidence = res.get("evidence", [])
    if isinstance(evidence, list) and corpus_norm:
        for i, ev in enumerate(evidence):
            if isinstance(ev, dict):
                ex = str(ev.get("verbatim_excerpt", ""))
                if ex.strip() and norm_cmp(ex) not in corpus_norm:
                    warnings.append(f"evidence[{i}] verbatim_excerpt did not match local corpus verbatim")

    if bundle_data and (bundle_data.get("low_ocr_annotation_ids") or bundle_data.get("unanchored_annotation_ids")):
        if status == "success" and not res.get("uncertainties"):
            warnings.append("Low OCR or unanchored annotations detected; uncertainties should not be empty with status='success'")

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "errors": critical_errors,
        "warnings": warnings,
        "contract_summary": {
            "case_id_expected": expected_case_id,
            "case_id_actual": res.get("case_id"),
            "missing_contract_fields": missing_fields,
            "missing_contract_files": missing_files,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-deadlocking V3 validator for annotation distillation result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--bundle-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    if not in_dir and case_path:
        in_dir = case_path.parent
    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else (Path.cwd() / "output"))
    bun_path = Path(args.bundle_json) if args.bundle_json else None
    if not bun_path:
        for cand in (Path("/app/work/annotation_bundle.json"), Path.cwd() / "work" / "annotation_bundle.json"):
            if cand.exists():
                bun_path = cand
                break

    rep = validate(case_path, bun_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
