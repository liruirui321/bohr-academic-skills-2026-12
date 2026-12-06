#!/usr/bin/env python3
"""
10-point deterministic output & provenance validator for challenge-2bfd9194
(Research Library & File Management).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import tarfile
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
FABRICATED_ZOTERO_RE = re.compile(r"(?:synced with private zotero account|live zotero cloud verified)", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus_strings(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".xml"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path,
    analysis_json_path: Path | None,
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

    # 1. case_id match
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. output_contract compliance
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

    # 3. Top-level keys & status
    for req_key in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if req_key not in res:
            errors.append(f"Missing top-level field '{req_key}' in result.json")

    status = res.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"Invalid status {status!r}; allowed: {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 4. Placeholder & fabricated private Zotero claim ban
    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        errors.append("Output contains forbidden placeholder text")
    if FABRICATED_ZOTERO_RE.search(raw_dump):
        errors.append("Output fabricates private Zotero account synchronization")

    # 5. File accounting conservation
    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        body = {}

    ls = body.get("library_summary", {})
    for k in ("total_input_files", "active_indexed_count", "duplicate_archived_count", "skipped_or_failed_count"):
        if k not in ls or not isinstance(ls.get(k), int) or ls[k] < 0:
            errors.append(f"library_summary.{k} must be a non-negative integer")
    if all(isinstance(ls.get(k), int) for k in ("total_input_files", "active_indexed_count", "duplicate_archived_count", "skipped_or_failed_count")):
        accounted = ls["active_indexed_count"] + ls["duplicate_archived_count"] + ls["skipped_or_failed_count"]
        if accounted != ls["total_input_files"]:
            errors.append(f"File accounting mismatch: active+dup+skipped ({accounted}) != total_input_files ({ls['total_input_files']})")

    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8"))
        exp_tot = analysis_data.get("library_summary", {}).get("total_input_files")
        if isinstance(exp_tot, int) and isinstance(ls.get("total_input_files"), int) and ls["total_input_files"] != exp_tot:
            errors.append(f"total_input_files ({ls['total_input_files']}) diverges from analyzer ({exp_tot})")

    # 6. Manifest SHA-256 validity, hash_verified, metadata provenance, and zero target collisions
    manifest = body.get("file_manifest", [])
    if isinstance(manifest, list):
        if isinstance(ls.get("active_indexed_count"), int) and isinstance(ls.get("duplicate_archived_count"), int):
            if len(manifest) != ls["active_indexed_count"] + ls["duplicate_archived_count"]:
                errors.append("file_manifest length != active_indexed_count + duplicate_archived_count")
        seen_targets: set[str] = set()
        for idx, item in enumerate(manifest):
            if not isinstance(item, dict):
                errors.append(f"file_manifest[{idx}] must be an object")
                continue
            sha = str(item.get("sha256", ""))
            if not SHA256_RE.match(sha):
                errors.append(f"file_manifest[{idx}] invalid sha256: {sha!r}")
            if item.get("hash_verified") is not True:
                errors.append(f"file_manifest[{idx}] must verify post-copy hash (hash_verified=True)")
            tgt = str(item.get("target_rel_path", "")).strip()
            if not tgt:
                errors.append(f"file_manifest[{idx}] missing target_rel_path")
            elif tgt in seen_targets:
                errors.append(f"Target path collision (overwrite risk) in file_manifest: {tgt}")
            seen_targets.add(tgt)
            meta = item.get("metadata", {})
            prov = item.get("metadata_provenance", {})
            if isinstance(meta, dict) and isinstance(prov, dict):
                for fld, val in meta.items():
                    if val is not None and val != "" and fld not in prov:
                        errors.append(f"file_manifest[{idx}] populated metadata.{fld} without metadata_provenance.{fld}")

    # 7. Operations log & rollback plan presence
    ops = body.get("operations_log", [])
    rb = body.get("rollback_plan", [])
    if not isinstance(ops, list) or (isinstance(manifest, list) and manifest and len(ops) == 0):
        errors.append("operations_log must be non-empty when files are processed")
    if not isinstance(rb, list) or (isinstance(manifest, list) and manifest and len(rb) == 0):
        errors.append("rollback_plan must be non-empty when files are materialized")

    # 8. Skipped files count consistency
    skipped = body.get("skipped_or_anomalous_files", [])
    if isinstance(skipped, list) and isinstance(ls.get("skipped_or_failed_count"), int):
        if len(skipped) != ls["skipped_or_failed_count"]:
            errors.append(f"skipped_or_anomalous_files count ({len(skipped)}) != skipped_or_failed_count ({ls['skipped_or_failed_count']})")

    # 9. Evidence grounding
    evidence = res.get("evidence", [])
    if status in ("success", "partial") and (not isinstance(evidence, list) or len(evidence) == 0):
        errors.append("evidence must be non-empty when status is 'success' or 'partial'")
    corpus_norm = collect_corpus_strings(input_dir or case_json_path.parent, analysis_data)
    if isinstance(evidence, list):
        for idx, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{idx}] must be an object")
                continue
            for req in ("element_id", "source_document_id", "locator", "verbatim_excerpt"):
                if not str(ev.get(req, "")).strip():
                    errors.append(f"evidence[{idx}] missing '{req}'")
            ex = str(ev.get("verbatim_excerpt", ""))
            if ex.strip() and corpus_norm and norm_cmp(ex) not in corpus_norm:
                errors.append(f"evidence[{idx}] verbatim_excerpt is not grounded in local corpus")

    # 10. Honest partial/uncertainty when skipped/anomalous files or metadata conflicts exist
    unc = res.get("uncertainties", [])
    if isinstance(ls.get("skipped_or_failed_count"), int) and ls["skipped_or_failed_count"] > 0:
        if status == "success" and not unc:
            errors.append("Cannot claim status='success' with empty uncertainties when anomalous/skipped files exist")

    m_rec = body.get("metadata_reconciliation", [])
    if isinstance(m_rec, list) and any(isinstance(x, dict) and x.get("conflict") is True for x in m_rec):
        if status == "success" and not unc:
            errors.append("Cannot claim status='success' with empty uncertainties when metadata_reconciliation has conflict=True")

    # 11. 10% live post-copy re-hash parity + tar/manifest bundle verification when present
    lib_dir = out_dir / "library"
    if lib_dir.exists() and isinstance(manifest, list) and manifest:
        step = max(1, len(manifest) // max(1, math.ceil(len(manifest) * 0.1)))
        for idx in range(0, len(manifest), step):
            it = manifest[idx]
            tgt = str(it.get("target_rel_path", "")) if isinstance(it, dict) else ""
            fp = lib_dir / tgt
            if not fp.exists():
                errors.append(f"Materialized file missing for spot re-hash: library/{tgt}")
            else:
                h = hashlib.sha256(fp.read_bytes()).hexdigest()
                if h != it.get("sha256"):
                    errors.append(f"Post-copy SHA-256 mismatch for library/{tgt}: expected {it.get('sha256')}, got {h}")

    tar_p = out_dir / "library_bundle.tar.gz"
    if tar_p.exists() and isinstance(manifest, list):
        with tarfile.open(tar_p, "r:gz") as tf:
            members = [m for m in tf.getmembers() if m.isfile()]
        if len(members) != len(manifest):
            errors.append(f"library_bundle.tar.gz member count ({len(members)}) != manifest length ({len(manifest)})")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate research library result.json.")
    parser.add_argument("--case-json", required=True)
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    rep = validate(
        Path(args.case_json),
        Path(args.analysis_json) if args.analysis_json else None,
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
