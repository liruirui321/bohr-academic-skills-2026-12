#!/usr/bin/env python3
"""
Zero-deadlock validator for product-arena-10-760d1a0b (Reading 15: Literature Knowledge Graph, V2).

Exits 1 ONLY on fatal structural failures:
  1. Missing or invalid JSON in result.json
  2. Empty deliverable (empty result & empty claims/evidence, or missing required output_contract path)
  3. Wrong case_id when case.json has a non-empty case_id
  4. Unreplaced placeholder strings (TODO/TBD/FIXME/lorem ipsum/placeholder)

All metadata isolation, fabricated PDF page, provenance, merge/non-merge,
and >=3 query checks are emitted as advisory JSON warnings (exit 0).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)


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


def discover_corpus_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/app/work/corpus_index.json"), Path("work/corpus_index.json")):
        if cand.exists():
            return cand
    return None


def validate(case_json_path: Path | None, corpus_json_path: Path | None, out_dir: Path) -> dict[str, Any]:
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

    # Fatal 1: case_id exact match when present
    if expected_case_id and res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # Fatal 2: required output_contract paths & non-empty deliverable
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required") and spec.get("type") == "path" and spec.get("value"):
                tf = out_dir / str(spec["value"])
                if not tf.exists() or tf.stat().st_size == 0:
                    errors.append(f"output_contract missing or empty file: {spec['value']}")

    if not (bool(res.get("result")) or bool(res.get("claims")) or bool(res.get("evidence"))):
        errors.append("result.json deliverable is empty (missing result, claims, and evidence)")

    # Fatal 3: unreplaced placeholders
    if PLACEHOLDER_RE.search(json.dumps(res, ensure_ascii=False)):
        errors.append("Output contains unreplaced placeholder text (TODO/TBD/FIXME/lorem ipsum/placeholder)")

    # Advisory checks (exit 0)
    if not res.get("status"):
        warnings.append("Missing top-level 'status' field.")
    if "uncertainties" not in res:
        warnings.append("Missing top-level 'uncertainties' field.")

    corpus_docs: dict[str, dict[str, Any]] = {}
    corpus_text_by_sid: dict[str, str] = {}
    if corpus_json_path and corpus_json_path.exists():
        try:
            cdata = json.loads(corpus_json_path.read_text(encoding="utf-8"))
            for d in cdata.get("documents", []):
                sid = d["source_id"]
                corpus_docs[sid] = d
                corpus_text_by_sid[sid] = norm_cmp(" ".join(p.get("text", "") for p in d.get("paragraphs", [])))
        except Exception as exc:
            warnings.append(f"Advisory corpus_json read warning: {exc}")

    body = res.get("result") if isinstance(res.get("result"), dict) else {}
    out_docs = body.get("documents", [])
    if len(corpus_docs) >= 2 and isinstance(out_docs, list):
        out_sids = {d.get("source_id") for d in out_docs if isinstance(d, dict)}
        missing_sids = set(corpus_docs) - out_sids
        if missing_sids:
            warnings.append(f"result.documents missing independent source_id(s): {sorted(missing_sids)}")
        if len(out_docs) >= 2 and isinstance(out_docs[0], dict) and isinstance(out_docs[1], dict):
            d0, d1 = out_docs[0], out_docs[1]
            if d0.get("doi") and d1.get("doi") and d0["doi"] == d1["doi"] and d0.get("source_id") != d1.get("source_id"):
                warnings.append(f"Cross-paper DOI bleed between {d0.get('source_id')} and {d1.get('source_id')}")
            if d0.get("title") and d1.get("title") and d0["title"] == d1["title"] and d0.get("source_id") != d1.get("source_id"):
                warnings.append(f"Cross-paper title bleed between {d0.get('source_id')} and {d1.get('source_id')}")

    for elem in [*(body.get("nodes") or []), *(body.get("edges") or [])]:
        if not isinstance(elem, dict):
            continue
        for pv in elem.get("provenance", []) if isinstance(elem.get("provenance"), list) else []:
            if not isinstance(pv, dict):
                continue
            sid = str(pv.get("source_id", ""))
            pg = pv.get("page")
            exc = str(pv.get("verbatim_excerpt", ""))
            if sid in corpus_docs and not corpus_docs[sid].get("has_pdf_pages", False) and pg is not None:
                warnings.append(f"Fabricated PDF page={pg!r} for non-PDF source {sid!r}")
            if sid in corpus_text_by_sid and len(norm_cmp(exc)) >= 12 and norm_cmp(exc) not in corpus_text_by_sid[sid]:
                warnings.append(f"Provenance excerpt not found verbatim in {sid!r}: {exc[:60]!r}")

    if len(corpus_docs) >= 2 and not body.get("non_merge_conflicts"):
        warnings.append("Multi-paper corpus should document non_merge_conflicts to prevent study conflation.")
    if len(body.get("queries") or []) < 3:
        warnings.append("Recommended at least 3 executed queries in result.queries.")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-deadlock validator for Reading 15 KG output (V2).")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--corpus-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    case_p = discover_case_json(args.case_json)
    out_dir = discover_out_dir(args.out_dir)
    corpus_p = discover_corpus_json(args.corpus_json)

    report = validate(case_p, corpus_p, out_dir)
    txt = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
