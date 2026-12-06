#!/usr/bin/env python3
"""
10-point deterministic output & statistical integrity validator for challenge-c0e1e220
(Statistical Analysis & Result Interpretation).

Validates:
1. case_id match & output_contract compliance
2. Top-level keys & allowed status enum
3. Descriptive statistics conservation (n + missing_count, q1 <= median <= q3, min <= max, parity with stats_analysis.json)
4. Every inferential test checks assumptions (normality_ok + homoscedasticity_ok)
5. Multi-group design guard: group_count >= 3 CANNOT use two-sample t-test
6. Multiple comparison guard: >= 2 tests require adjusted_p_value
7. Matched effect size + 95% confidence interval completeness (ci_low <= estimate <= ci_high)
8. Anti-overclaim ban (prohibits "p < 0.05 proves efficacy" / "证明有效")
9. Grounded verbatim evidence excerpts
10. Placeholder ban
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
OVERCLAIM_RE = re.compile(r"(?:\bproves?\s+(?:efficacy|causality|that\s+the\s+hypothesis)\b|证明有效|证实因果)", re.I)


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def collect_corpus(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".txt", ".md", ".csv", ".tsv"):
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

    # 1. case_id & output_contract
    if res.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict) and spec.get("required", False):
                if spec.get("type") == "path" and spec.get("value"):
                    tf = out_dir / str(spec["value"])
                    if not tf.exists() or tf.stat().st_size == 0:
                        errors.append(f"output_contract missing/empty file: {spec['value']}")
                elif fname not in res and fname not in res.get("result", {}):
                    errors.append(f"output_contract missing field: {fname}")

    # 2. Top-level keys & status
    for k in ("result", "evidence", "status", "status_reason", "uncertainties"):
        if k not in res:
            errors.append(f"Missing top-level field '{k}'")
    if res.get("status") not in ALLOWED_STATUS:
        errors.append(f"Invalid status {res.get('status')!r}")
    if not isinstance(res.get("status_reason"), str) or not res.get("status_reason", "").strip():
        errors.append("status_reason must be a non-empty string")

    # 3. Placeholder & overclaim bans
    dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(dump):
        errors.append("Output contains forbidden placeholder text")
    if OVERCLAIM_RE.search(dump):
        errors.append("Output contains forbidden p-value overclaim ('proves efficacy' / '证明有效')")

    body = res.get("result", {})
    if not isinstance(body, dict):
        errors.append("result must be an object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    analysis_data = json.loads(analysis_json_path.read_text(encoding="utf-8")) if analysis_json_path and analysis_json_path.exists() else None
    ref_desc: dict[str, dict[str, Any]] = {}
    if analysis_data:
        for t in analysis_data.get("tables", []):
            for d in t.get("descriptive_statistics", []):
                ref_desc[str(d.get("column", ""))] = d

    # 4. Descriptive statistics sanity & parity
    dlist = body.get("descriptive_statistics", [])
    for idx, d in enumerate(dlist if isinstance(dlist, list) else []):
        if not isinstance(d, dict):
            continue
        n_val = d.get("n")
        if not isinstance(n_val, int) or n_val < 0:
            errors.append(f"descriptive_statistics[{idx}] invalid n={n_val!r}")
        if all(isinstance(d.get(x), (int, float)) for x in ("min", "q1", "median", "q3", "max")):
            if not (d["min"] <= d["q1"] <= d["median"] <= d["q3"] <= d["max"]):
                errors.append(f"descriptive_statistics[{idx}] quantile ordering violated")
        col = str(d.get("column", ""))
        if col in ref_desc:
            if n_val != ref_desc[col].get("n"):
                errors.append(f"Descriptive n mismatch for {col}: got {n_val}, expected {ref_desc[col].get('n')}")
            if isinstance(d.get("mean"), (int, float)) and not math.isclose(float(d["mean"]), float(ref_desc[col]["mean"]), rel_tol=0.01, abs_tol=1e-4):
                errors.append(f"Descriptive mean mismatch for {col}: got {d['mean']}, expected {ref_desc[col]['mean']}")

    # 5. Inferential tests integrity
    tests = body.get("inferential_tests", [])
    m_tests = len(tests) if isinstance(tests, list) else 0
    for idx, t in enumerate(tests if isinstance(tests, list) else []):
        if not isinstance(t, dict):
            errors.append(f"inferential_tests[{idx}] must be an object")
            continue
        tname = str(t.get("test_name", "")).lower()
        gcnt = t.get("group_count")
        if isinstance(gcnt, int) and gcnt >= 3 and "t_test" in tname:
            errors.append(f"inferential_tests[{idx}] misuses two-sample t-test on group_count={gcnt}")
        ac = t.get("assumptions_checked")
        if not isinstance(ac, dict) or "normality_ok" not in ac or "homoscedasticity_ok" not in ac:
            errors.append(f"inferential_tests[{idx}] missing assumptions_checked (normality_ok, homoscedasticity_ok)")
        pv = t.get("p_value")
        if not isinstance(pv, (int, float)) or not (0.0 <= float(pv) <= 1.0):
            errors.append(f"inferential_tests[{idx}] invalid p_value={pv!r}")
        if m_tests >= 2 and ("adjusted_p_value" not in t or t.get("adjusted_p_value") is None):
            errors.append(f"inferential_tests[{idx}] missing adjusted_p_value for {m_tests} simultaneous tests")
        eff = t.get("effect_size")
        if not isinstance(eff, dict) or not eff.get("metric") or eff.get("value") is None:
            errors.append(f"inferential_tests[{idx}] missing effect_size metric/value")
        ci = t.get("confidence_interval")
        if not isinstance(ci, dict) or not all(isinstance(ci.get(k), (int, float)) for k in ("estimate", "ci_95_low", "ci_95_high")):
            errors.append(f"inferential_tests[{idx}] missing complete confidence_interval bounds")
        elif not (float(ci["ci_95_low"]) <= float(ci["estimate"]) <= float(ci["ci_95_high"])):
            errors.append(f"inferential_tests[{idx}] confidence_interval ordering violated")
        if isinstance(gcnt, int) and gcnt >= 3:
            ph = t.get("post_hoc_comparisons")
            if not isinstance(ph, list) or not ph:
                errors.append(f"inferential_tests[{idx}] group_count={gcnt} requires non-empty post_hoc_comparisons")
            elif any(p.get("adjusted_p_value") is None for p in ph if isinstance(p, dict)):
                errors.append(f"inferential_tests[{idx}] post_hoc_comparisons missing adjusted_p_value")

    interp = body.get("interpretation_summary", {})
    if isinstance(interp, dict) and isinstance(interp.get("per_conclusion"), list):
        for idx, pc in enumerate(interp["per_conclusion"]):
            if not isinstance(pc, dict):
                continue
            txt = json.dumps(pc, ensure_ascii=False).lower()
            if "significant" in txt and ("effect" in txt or "difference" in txt) and not pc.get("test_id"):
                warnings.append(f"per_conclusion[{idx}] mentions significance without linking test_id")
            if "human_review_required" not in pc:
                warnings.append(f"per_conclusion[{idx}] missing human_review_required boolean")

    cleaned_csv = out_dir / "cleaned_table.csv"
    if cleaned_csv.exists() and analysis_data and isinstance(analysis_data.get("tables"), list) and analysis_data["tables"]:
        with cleaned_csv.open("r", encoding="utf-8", errors="replace", newline="") as f:
            csv_rows = max(0, sum(1 for _ in csv.reader(f)) - 1)
        max_analytic = max((int(t.get("analytic_rows", 0)) for t in analysis_data["tables"]), default=0)
        if max_analytic and csv_rows != max_analytic:
            errors.append(f"cleaned_table.csv row count ({csv_rows}) != max analytic_rows ({max_analytic})")

    # 6. Evidence grounding
    corpus = collect_corpus(input_dir, analysis_data)
    ev_list = res.get("evidence", [])
    if res.get("status") in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list):
        errors.append("evidence must be non-empty")
    for idx, ev in enumerate(ev_list if isinstance(ev_list, list) else []):
        if not isinstance(ev, dict) or not ev.get("source_document_id") or not ev.get("locator"):
            errors.append(f"evidence[{idx}] missing source_document_id or locator")
            continue
        ex = str(ev.get("verbatim_excerpt", ""))
        if not ex.strip():
            errors.append(f"evidence[{idx}] empty verbatim_excerpt")
        elif corpus and norm_cmp(ex) not in corpus:
            errors.append(f"evidence[{idx}] verbatim_excerpt not grounded in input corpus: {ex[:80]!r}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate statistical outputs for challenge-c0e1e220.")
    ap.add_argument("--case-json", required=True, type=Path)
    ap.add_argument("--analysis-json", required=False, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--input-dir", required=False, type=Path)
    ap.add_argument("--out", required=False, type=Path)
    args = ap.parse_args()

    in_dir = args.input_dir or args.case_json.parent
    report = validate(args.case_json, args.analysis_json, args.out_dir, in_dir)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
