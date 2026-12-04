#!/usr/bin/env python3
"""
Non-deadlocking deterministic output & statistical integrity validator for challenge-c0e1e220 (v2.0.0).

Critical errors (exit 1) are strictly limited to:
1. Missing or invalid result.json
2. Empty deliverable (result missing/empty or required output_contract file/field missing/empty)
3. Missing/mismatched case_id when case.json provides one
4. Unreplaced placeholders (TODO / TBD / FIXME / lorem ipsum / placeholder / [insert...)

All statistical integrity, parity, assumption-check, multiple-testing, effect-size, CI,
anti-overclaim, and evidence-grounding rules are reported as advisory warnings[] (exit 0).
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

ALLOWED_STATUS = {"success", "partial", "cannot_determine", "failed"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|lorem ipsum|placeholder)\b|\[insert\b", re.I)
OVERCLAIM_RE = re.compile(r"(?:\bproves?\s+(?:efficacy|causality|that\s+the\s+hypothesis)\b|证明有效|证实因果)", re.I)
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "output", "work", "skills"}
ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "latin-1")
FILE_EXT_RE = re.compile(r"\.(?:json|md|csv|tsv|txt|png|svg|html|sqlite|db)$", re.I)


def read_text_tolerant(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ENCODINGS:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def norm_cmp(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def resolve_input_dir(explicit: Path | None, case_json: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    if case_json is not None and case_json.exists():
        return case_json.parent
    for cand in (Path("/input"), Path("/app/input"), Path.cwd() / "input"):
        if cand.exists() and cand.is_dir():
            return cand
    cwd = Path.cwd()
    if (cwd / "case.json").exists() or (cwd / "task.md").exists():
        return cwd
    return None


def resolve_case_json(explicit: Path | None, input_dir: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    cands: list[Path] = []
    if input_dir is not None:
        cands.append(input_dir / "case.json")
    cands.extend([Path("/input/case.json"), Path("/app/input/case.json"), Path.cwd() / "input" / "case.json", Path.cwd() / "case.json"])
    for cand in cands:
        if cand.exists() and cand.is_file():
            return cand
    return None


def resolve_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    return Path("/app/output") if Path("/app").exists() else Path.cwd() / "output"


def resolve_analysis_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/app/work/stats_analysis.json"), Path.cwd() / "work" / "stats_analysis.json", Path.cwd() / "stats_analysis.json"):
        if cand.exists() and cand.is_file():
            return cand
    return None


def collect_corpus(input_dir: Path | None, analysis_data: dict[str, Any] | None) -> str:
    chunks: list[str] = []
    if analysis_data:
        chunks.append(json.dumps(analysis_data, ensure_ascii=False))
    if input_dir and input_dir.exists():
        if input_dir.resolve() == Path.cwd().resolve():
            candidates = sorted(p for p in input_dir.iterdir() if p.is_file())
        else:
            candidates = sorted(
                p for p in input_dir.rglob("*")
                if p.is_file() and not any(part in SKIP_DIRS for part in p.relative_to(input_dir).parts)
            )
        for p in candidates:
            if p.suffix.lower() in (".json", ".txt", ".md", ".csv", ".tsv"):
                try:
                    chunks.append(read_text_tolerant(p))
                except OSError:
                    pass
    return norm_cmp(" ".join(chunks))


def _is_non_empty(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip())
    if isinstance(val, (list, dict, set, tuple)):
        return len(val) > 0
    return True


def _resolve_contract_path(out_dir: Path, raw_rel: str) -> Path:
    s = raw_rel.strip()
    if s.startswith("/app/output/"):
        s = s[len("/app/output/"):]
    elif s.startswith("output/"):
        s = s[len("output/"):]
    return out_dir / s


def _check_output_contract(contract: Any, res: dict[str, Any], body: Any, out_dir: Path, critical_errors: list[str]) -> None:
    body_dict = body if isinstance(body, dict) else {}
    if isinstance(contract, dict):
        for fname, spec in contract.items():
            if isinstance(spec, dict):
                if spec.get("required") is False:
                    continue
                p_val = spec.get("value") or spec.get("path")
                if spec.get("type") == "path" or (p_val and FILE_EXT_RE.search(str(p_val))):
                    if p_val:
                        tf = _resolve_contract_path(out_dir, str(p_val))
                        if not tf.exists() or tf.stat().st_size == 0:
                            critical_errors.append(f"output_contract missing/empty file: {p_val}")
                else:
                    val = res.get(fname, body_dict.get(fname))
                    if not _is_non_empty(val):
                        critical_errors.append(f"output_contract missing/empty field: {fname}")
            elif isinstance(spec, str) and FILE_EXT_RE.search(spec):
                tf = _resolve_contract_path(out_dir, spec)
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing/empty file: {spec}")
            else:
                val = res.get(fname, body_dict.get(fname))
                if not _is_non_empty(val):
                    critical_errors.append(f"output_contract missing/empty field: {fname}")
    elif isinstance(contract, list):
        for item in contract:
            if not isinstance(item, str) or not item.strip():
                continue
            if FILE_EXT_RE.search(item):
                tf = _resolve_contract_path(out_dir, item)
                if not tf.exists() or tf.stat().st_size == 0:
                    critical_errors.append(f"output_contract missing/empty file: {item}")
            else:
                val = res.get(item, body_dict.get(item))
                if not _is_non_empty(val):
                    critical_errors.append(f"output_contract missing/empty field: {item}")


def validate(
    case_json_path: Path | None,
    analysis_json_path: Path | None,
    out_dir: Path,
    input_dir: Path | None = None,
) -> dict[str, Any]:
    critical_errors: list[str] = []
    warnings: list[str] = []

    case_data: dict[str, Any] = {}
    if case_json_path is not None and case_json_path.exists():
        try:
            loaded = json.loads(read_text_tolerant(case_json_path))
            if isinstance(loaded, dict):
                case_data = loaded
        except json.JSONDecodeError as exc:
            warnings.append(f"Invalid JSON in case.json ({case_json_path}): {exc}")
    else:
        warnings.append("case.json not found; skipped case_id and output_contract enforcement.")

    expected_case_id = str(case_data.get("case_id") or "").strip()
    contract = case_data.get("output_contract", {})

    result_path = out_dir / "result.json"
    if not result_path.exists():
        critical_errors.append(f"Missing required {result_path}")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "summary": {"critical_error_count": len(critical_errors), "warning_count": len(warnings), "out_dir": str(out_dir)},
        }

    try:
        res = json.loads(read_text_tolerant(result_path))
    except json.JSONDecodeError as exc:
        critical_errors.append(f"Invalid JSON in result.json: {exc}")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "summary": {"critical_error_count": len(critical_errors), "warning_count": len(warnings), "out_dir": str(out_dir)},
        }

    if not isinstance(res, dict) or not res:
        critical_errors.append("result.json must be a non-empty JSON object")
        return {
            "valid": False,
            "critical_errors": critical_errors,
            "warnings": warnings,
            "summary": {"critical_error_count": len(critical_errors), "warning_count": len(warnings), "out_dir": str(out_dir)},
        }

    # --- CRITICAL CHECKS ONLY ---
    # 1. case_id match when case.json provides one
    if expected_case_id:
        got_id = str(res.get("case_id") or "").strip()
        if not got_id or got_id != expected_case_id:
            critical_errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {res.get('case_id')!r}")

    # 2. Non-empty deliverable & dynamic output_contract
    body = res.get("result")
    if not _is_non_empty(body):
        critical_errors.append("Empty deliverable: 'result' is missing or empty")

    if contract:
        _check_output_contract(contract, res, body, out_dir, critical_errors)

    # 3. Unreplaced placeholders
    dump = json.dumps(res, ensure_ascii=False)
    if PLACEHOLDER_RE.search(dump):
        critical_errors.append("Output contains forbidden unreplaced placeholder text (TODO/TBD/FIXME/placeholder/[insert)")

    # --- ADVISORY WARNINGS (non-blocking) ---
    for k in ("evidence", "status", "status_reason", "uncertainties"):
        if k not in res:
            warnings.append(f"Missing recommended top-level field '{k}'")
    if res.get("status") not in ALLOWED_STATUS:
        warnings.append(f"Non-standard status {res.get('status')!r}; expected one of {sorted(ALLOWED_STATUS)}")
    if not isinstance(res.get("status_reason"), str) or not str(res.get("status_reason", "")).strip():
        warnings.append("status_reason should be a non-empty string")
    if OVERCLAIM_RE.search(dump):
        warnings.append("Detected potential p-value overclaim ('proves efficacy' / '证明有效' / '证实因果')")

    body_dict = body if isinstance(body, dict) else {}
    if not isinstance(body, dict):
        warnings.append("'result' is not a JSON object; skipped structured statistical integrity checks")

    analysis_data: dict[str, Any] | None = None
    if analysis_json_path and analysis_json_path.exists():
        try:
            analysis_data = json.loads(read_text_tolerant(analysis_json_path))
        except json.JSONDecodeError:
            warnings.append(f"Could not parse analysis JSON at {analysis_json_path}")

    ref_desc: dict[str, dict[str, Any]] = {}
    if isinstance(analysis_data, dict):
        for t in analysis_data.get("tables", []):
            for d in t.get("descriptive_statistics", []):
                ref_desc[str(d.get("column", ""))] = d

    # Descriptive statistics sanity & parity
    dlist = body_dict.get("descriptive_statistics", [])
    for idx, d in enumerate(dlist if isinstance(dlist, list) else []):
        if not isinstance(d, dict):
            continue
        n_val = d.get("n")
        if not isinstance(n_val, int) or n_val < 0:
            warnings.append(f"descriptive_statistics[{idx}] invalid n={n_val!r}")
        if all(isinstance(d.get(x), (int, float)) for x in ("min", "q1", "median", "q3", "max")):
            if not (d["min"] <= d["q1"] <= d["median"] <= d["q3"] <= d["max"]):
                warnings.append(f"descriptive_statistics[{idx}] quantile ordering violated")
        col = str(d.get("column", ""))
        if col in ref_desc:
            if n_val != ref_desc[col].get("n"):
                warnings.append(f"Descriptive n mismatch for {col}: got {n_val}, expected {ref_desc[col].get('n')}")
            if isinstance(d.get("mean"), (int, float)) and isinstance(ref_desc[col].get("mean"), (int, float)):
                if not math.isclose(float(d["mean"]), float(ref_desc[col]["mean"]), rel_tol=0.01, abs_tol=1e-4):
                    warnings.append(f"Descriptive mean mismatch for {col}: got {d['mean']}, expected {ref_desc[col]['mean']}")

    # Inferential tests integrity
    tests = body_dict.get("inferential_tests", [])
    m_tests = len(tests) if isinstance(tests, list) else 0
    for idx, t in enumerate(tests if isinstance(tests, list) else []):
        if not isinstance(t, dict):
            warnings.append(f"inferential_tests[{idx}] should be an object")
            continue
        tname = str(t.get("test_name", "")).lower()
        gcnt = t.get("group_count")
        if isinstance(gcnt, int) and gcnt >= 3 and "t_test" in tname:
            warnings.append(f"inferential_tests[{idx}] misuses two-sample t-test on group_count={gcnt}")
        ac = t.get("assumptions_checked")
        if not isinstance(ac, dict) or "normality_ok" not in ac or "homoscedasticity_ok" not in ac:
            warnings.append(f"inferential_tests[{idx}] missing assumptions_checked (normality_ok, homoscedasticity_ok)")
        pv = t.get("p_value")
        if not isinstance(pv, (int, float)) or not (0.0 <= float(pv) <= 1.0):
            warnings.append(f"inferential_tests[{idx}] invalid p_value={pv!r}")
        if m_tests >= 2 and ("adjusted_p_value" not in t or t.get("adjusted_p_value") is None):
            warnings.append(f"inferential_tests[{idx}] missing adjusted_p_value for {m_tests} simultaneous tests")
        eff = t.get("effect_size")
        if not isinstance(eff, dict) or not eff.get("metric") or eff.get("value") is None:
            warnings.append(f"inferential_tests[{idx}] missing effect_size metric/value")
        ci = t.get("confidence_interval")
        if not isinstance(ci, dict) or not all(isinstance(ci.get(k), (int, float)) for k in ("estimate", "ci_95_low", "ci_95_high")):
            warnings.append(f"inferential_tests[{idx}] missing complete confidence_interval bounds")
        elif not (float(ci["ci_95_low"]) <= float(ci["estimate"]) <= float(ci["ci_95_high"])):
            warnings.append(f"inferential_tests[{idx}] confidence_interval ordering violated")

    # Evidence grounding
    corpus = collect_corpus(input_dir, analysis_data)
    ev_list = res.get("evidence", [])
    if res.get("status") in ("success", "partial") and (not isinstance(ev_list, list) or not ev_list):
        warnings.append("evidence should be non-empty for success/partial status")
    for idx, ev in enumerate(ev_list if isinstance(ev_list, list) else []):
        if not isinstance(ev, dict) or not ev.get("source_document_id") or not ev.get("locator"):
            warnings.append(f"evidence[{idx}] missing source_document_id or locator")
            continue
        ex = str(ev.get("verbatim_excerpt", ""))
        if not ex.strip():
            warnings.append(f"evidence[{idx}] empty verbatim_excerpt")
        elif corpus and norm_cmp(ex) not in corpus:
            warnings.append(f"evidence[{idx}] verbatim_excerpt not grounded in input corpus: {ex[:80]!r}")

    return {
        "valid": len(critical_errors) == 0,
        "critical_errors": critical_errors,
        "warnings": warnings,
        "summary": {
            "critical_error_count": len(critical_errors),
            "warning_count": len(warnings),
            "case_id": res.get("case_id", ""),
            "out_dir": str(out_dir),
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate statistical outputs for challenge-c0e1e220 (v2.0.0).")
    ap.add_argument("--case-json", required=False, type=Path, help="Optional path to case.json")
    ap.add_argument("--analysis-json", required=False, type=Path, help="Optional path to stats_analysis.json")
    ap.add_argument("--out-dir", required=False, type=Path, help="Output directory (defaults to /app/output or ./output)")
    ap.add_argument("--input-dir", required=False, type=Path, help="Optional input directory")
    ap.add_argument("--out", required=False, type=Path, help="Optional validation report JSON path")
    args = ap.parse_args()

    in_dir = resolve_input_dir(args.input_dir, args.case_json)
    case_json = resolve_case_json(args.case_json, in_dir)
    if in_dir is None and case_json is not None:
        in_dir = case_json.parent
    out_dir = resolve_out_dir(args.out_dir)
    analysis_json = resolve_analysis_json(args.analysis_json)

    report = validate(case_json, analysis_json, out_dir, in_dir)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
