#!/usr/bin/env python3
"""
Zero-deadlock output & provenance validator for product-arena-08-3027d350 (Reading 01, V2).

Exits 1 ONLY on fatal structural failures:
  1. Missing or invalid JSON in result.json
  2. Empty deliverable (empty result & empty claims/evidence, or missing required output_contract path)
  3. Wrong case_id when case.json has a non-empty case_id
  4. Unreplaced placeholder strings (TODO/TBD/FIXME/lorem ipsum/placeholder)

All style, schema-preference, provenance-matching, encoding, and OCR checks
are emitted as advisory warnings with exit 0 so the agent never hits retry traps.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
CID_PUA_RE = re.compile(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def discover_case_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")):
        if cand.exists():
            return cand
    return None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    for cand in (Path("/app/output"), Path("output")):
        if (cand / "result.json").exists():
            return cand
    if Path("/app/output").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/output")
    return Path("output")


def discover_parsed_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/app/work/parsed_document.json"), Path("work/parsed_document.json")):
        if cand.exists():
            return cand
    return None


def validate(case_json_path: Path | None, parsed_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path and case_json_path.exists():
        try:
            case_data = json.loads(case_json_path.read_text(encoding="utf-8"))
        except Exception as exc:
            warnings.append(f"Could not parse case.json ({case_json_path}): {exc}")
    else:
        warnings.append("No case.json found; skipping case_id and output_contract file checks.")

    expected_case_id = str(case_data.get("case_id") or "")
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

    # Fatal 1: case_id exact match when present in case.json
    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # Fatal 2: empty deliverable / missing required output_contract path
    if isinstance(contract, dict):
        for field_name, spec in contract.items():
            if not isinstance(spec, dict) or not spec.get("required", False):
                continue
            if spec.get("type") == "path" and spec.get("value"):
                target_file = out_dir / str(spec["value"])
                if not target_file.exists() or target_file.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")
            elif field_name not in res and field_name not in (res.get("result") or {}):
                warnings.append(f"output_contract field '{field_name}' not found at top-level or result")

    has_body = bool(res.get("result")) or bool(res.get("claims")) or bool(res.get("evidence"))
    if not has_body:
        errors.append("result.json deliverable is empty (missing result, claims, and evidence)")

    # Fatal 3: unreplaced placeholders
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains unreplaced placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # Advisory checks (never exit 1)
    if not res.get("status"):
        warnings.append("Missing top-level 'status' field.")
    if "uncertainties" not in res:
        warnings.append("Missing top-level 'uncertainties' field.")
    if not res.get("claims") and not res.get("evidence"):
        warnings.append("Neither 'claims' nor 'evidence' is populated for provenance traceability.")

    if parsed_json_path and parsed_json_path.exists():
        try:
            pdata = json.loads(parsed_json_path.read_text(encoding="utf-8"))
            doc_pages = {d.get("source_document_id", ""): int(d.get("page_count", 0)) for d in pdata.get("documents", [])}
            corpus_norm = {}
            for d in pdata.get("documents", []):
                parts = [b.get("text", "") for b in d.get("blocks", [])]
                for tbl in d.get("tables", []):
                    parts.append(tbl.get("caption", ""))
                    parts.extend(str(c) for row in tbl.get("rows", []) for c in row)
                    parts.append(tbl.get("markdown", ""))
                for item in d.get("equations", []) + d.get("captions", []) + d.get("footnotes", []):
                    parts.append(item.get("text", ""))
                corpus_norm[d.get("source_document_id", "")] = norm_cmp(" ".join(parts))
            unreadable = [(d.get("source_document_id"), d.get("unreadable_pages")) for d in pdata.get("documents", []) if d.get("unreadable_pages")]
            if unreadable and str(res.get("status")) in ("success", "answered") and not res.get("uncertainties"):
                warnings.append(f"Parsed docs flagged unreadable pages {unreadable} while uncertainties is empty.")

            for idx, ev in enumerate(res.get("evidence") or res.get("claims") or []):
                if not isinstance(ev, dict):
                    continue
                did = str(ev.get("source_document_id") or ev.get("source_id") or "")
                pg = ev.get("page")
                exc = str(ev.get("verbatim_excerpt") or ev.get("evidence") or "")
                if did in doc_pages and isinstance(pg, int) and (pg < 1 or pg > max(1, doc_pages[did])):
                    warnings.append(f"provenance[{idx}] page {pg} out of bounds for {did} ({doc_pages[did]} pages)")
                if did in corpus_norm and len(norm_cmp(exc)) >= 12 and norm_cmp(exc) not in corpus_norm[did]:
                    warnings.append(f"provenance[{idx}] excerpt not exact substring in parsed blocks of {did}: {exc[:60]!r}")
        except Exception as exc:
            warnings.append(f"Advisory parsed_json cross-check skipped: {exc}")

    if CID_PUA_RE.search(json.dumps(res, ensure_ascii=False)) and not res.get("uncertainties"):
        warnings.append("Output contains CID/PUA replacement glyphs without entries in uncertainties.")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-deadlock validator for Reading 01 PDF parsing (V2).")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--parsed-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    case_path = discover_case_json(args.case_json)
    out_dir = discover_out_dir(args.out_dir)
    parsed_path = discover_parsed_json(args.parsed_json)

    report = validate(case_path, parsed_path, out_dir)
    out_txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(out_txt, encoding="utf-8")
    print(out_txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
