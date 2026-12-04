#!/usr/bin/env python3
"""
Non-deadlocking V2 validator for challenge-073af7d3 (Research Frontier & Trend Analysis).

Critical errors (exit 1) ONLY on:
  - missing/invalid result.json
  - empty deliverable / trend payload
  - case_id mismatch when present in live case.json
  - unreplaced template placeholders
  - missing required output_contract fields/files

All year-sum conservation, small-N inflection guardrails, evolution taxonomy,
representative criteria, gap exclusion evidence, and verbatim excerpt checks emit
structured `warnings[]` (exit 0).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed", "unable_to_determine"}
ALLOWED_SIGNALS = {"sustained_inflection", "small_sample_fluctuation", "steady_plateau", "insufficient_span"}
ALLOWED_EVOLUTION = {"emerging", "growing", "merging", "splitting", "declining", "terminology_drift"}
ALLOWED_REP_CRITERIA = {
    "foundational_method", "recent_frontier_shift", "regime_boundary_case",
    "benchmark_dataset", "negative_or_failure_study", "high_centrality_bridge",
}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|EXAMPLE-NOT-A-TEST-CASE)\b|\[insert\b|<placeholder>", re.I)
GLOBAL_OVERCLAIM_RE = re.compile(r"(?:100% global frontier|exhaustive worldwide literature|all papers ever published)", re.I)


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


def collect_corpus_strings(input_dir: Path | None, ana_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if ana_data:
        chunks.append(json.dumps(ana_data, ensure_ascii=False))
    if input_dir and input_dir.exists() and input_dir.resolve() != Path.cwd().resolve():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".bib"):
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def validate(
    case_json_path: Path | None,
    analysis_json_path: Path | None,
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

    has_payload = any(bool(res.get(k)) for k in ("result", "deliverable", "temporal_trends", "research_gaps"))
    if not has_payload and res.get("status") not in ("cannot_determine", "failed", "unable_to_determine"):
        critical_errors.append("Empty deliverable: result.json has no trend analysis payload")

    raw_dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw_dump):
        critical_errors.append("Output contains forbidden placeholder text")

    # Advisory diagnostics (warnings only)
    status = res.get("status")
    if status not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {status!r}")
    if GLOBAL_OVERCLAIM_RE.search(raw_dump):
        warnings.append("Output overclaims exhaustive global literature coverage from a bounded local corpus")

    body = res.get("result", {}) if isinstance(res.get("result"), dict) else {}
    cs = body.get("corpus_summary", {})
    trends = body.get("temporal_trends", [])
    ana_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        try:
            ana_data = json.loads(analysis_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass

    if isinstance(cs, dict) and isinstance(trends, list) and trends:
        sum_yr = sum(int(t.get("record_count", 0)) for t in trends if isinstance(t, dict) and isinstance(t.get("record_count"), int))
        dedup = cs.get("deduplicated_record_count")
        unk = cs.get("unknown_year_count", 0)
        if isinstance(dedup, int) and isinstance(unk, int) and sum_yr + unk != dedup:
            warnings.append(f"Annual count conservation mismatch: sum(year counts)={sum_yr} + unknown_year={unk} != deduplicated={dedup}")

    small_n_detected = False
    if isinstance(trends, list):
        for i, t in enumerate(trends):
            if isinstance(t, dict):
                cnt = t.get("record_count", 0)
                sig = t.get("signal_classification")
                if sig and sig not in ALLOWED_SIGNALS:
                    warnings.append(f"temporal_trends[{i}] non-standard signal_classification {sig!r}")
                if isinstance(cnt, int) and cnt < 5:
                    small_n_detected = True
                    if sig == "sustained_inflection":
                        warnings.append(f"temporal_trends[{i}] (year={t.get('year')}) has count={cnt} < 5; avoid 'sustained_inflection'")

    evo = body.get("topic_evolution", [])
    if isinstance(evo, list):
        for i, e in enumerate(evo):
            if isinstance(e, dict) and e.get("evolution_type") not in ALLOWED_EVOLUTION:
                warnings.append(f"topic_evolution[{i}] non-standard evolution_type {e.get('evolution_type')!r}")

    reps = body.get("representative_works", [])
    if isinstance(reps, list):
        for i, r in enumerate(reps):
            if isinstance(r, dict) and r.get("selection_criterion") not in ALLOWED_REP_CRITERIA:
                warnings.append(f"representative_works[{i}] non-standard selection_criterion {r.get('selection_criterion')!r}")

    gaps = body.get("research_gaps", [])
    if isinstance(gaps, list):
        for i, g in enumerate(gaps):
            if isinstance(g, dict):
                if not str(g.get("search_scope_checked", "")).strip() or not str(g.get("exclusion_evidence", "")).strip():
                    warnings.append(f"research_gaps[{i}] missing search_scope_checked or exclusion_evidence")
                if not isinstance(g.get("supporting_record_ids"), list) or not g.get("supporting_record_ids"):
                    warnings.append(f"research_gaps[{i}] must cite supporting_record_ids")

    corpus_norm = collect_corpus_strings(input_dir or (case_json_path.parent if case_json_path else None), ana_data)
    evidence = res.get("evidence", [])
    if isinstance(evidence, list) and corpus_norm:
        for i, ev in enumerate(evidence):
            if isinstance(ev, dict):
                ex = str(ev.get("verbatim_excerpt", ""))
                if ex.strip() and norm_cmp(ex) not in corpus_norm:
                    warnings.append(f"evidence[{i}] verbatim_excerpt did not match local corpus verbatim")

    if small_n_detected and not res.get("uncertainties"):
        warnings.append("uncertainties should warn about small-sample (<5) counts")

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
    parser = argparse.ArgumentParser(description="Non-deadlocking V2 validator for research trend result.json.")
    parser.add_argument("--case-json", default="")
    parser.add_argument("--analysis-json", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--input-dir", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    in_dir = Path(args.input_dir) if args.input_dir else None
    case_path = discover_case_json(args.case_json, in_dir)
    if not in_dir and case_path:
        in_dir = case_path.parent
    out_dir = Path(args.out_dir) if args.out_dir else (Path("/app/output") if Path("/app").exists() else (Path.cwd() / "output"))
    ana_path = Path(args.analysis_json) if args.analysis_json else None
    if not ana_path:
        for cand in (Path("/app/work/trend_analysis.json"), Path.cwd() / "work" / "trend_analysis.json"):
            if cand.exists():
                ana_path = cand
                break

    rep = validate(case_path, ana_path, out_dir, in_dir)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
