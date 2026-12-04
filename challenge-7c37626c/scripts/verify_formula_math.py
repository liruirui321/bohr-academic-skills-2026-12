#!/usr/bin/env python3
"""
SymPy + Safe-AST symbolic, dimensional/unit, and numerical verification engine (V2)
for challenge-7c37626c (Formula Parsing & Mathematical Reasoning).

Capabilities:
  - SymPy symbolic equivalence checking (`simplify(lhs - rhs) == 0`) & free symbol detection
  - SI / compound dimensional consistency checker (`W == J/s`, `Pa == N/m^2`, etc.)
  - Safe SymPy / Python-AST numerical substitution (never uses eval(); never 0-fills missing vars)
  - Explicit `/app/output/result.json` output writer honoring live `output_contract`
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import operator
import os
import re
from pathlib import Path
from typing import Any

try:
    import sympy as sp  # type: ignore
except ImportError:  # pragma: no cover
    sp = None

SAFE_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
SAFE_UNARYOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
SAFE_FUNCS = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "exp": math.exp, "log": math.log, "log10": math.log10,
    "sqrt": math.sqrt, "abs": abs,
}
SAFE_CONSTS = {"pi": math.pi, "e": math.e}

# Base SI dimensions: (kg, m, s, A, K, mol, cd)
UNIT_DIMS: dict[str, tuple[int, ...]] = {
    "dimensionless": (0, 0, 0, 0, 0, 0, 0),
    "1": (0, 0, 0, 0, 0, 0, 0),
    "%": (0, 0, 0, 0, 0, 0, 0),
    "kg": (1, 0, 0, 0, 0, 0, 0),
    "g": (1, 0, 0, 0, 0, 0, 0),
    "mg": (1, 0, 0, 0, 0, 0, 0),
    "m": (0, 1, 0, 0, 0, 0, 0),
    "cm": (0, 1, 0, 0, 0, 0, 0),
    "mm": (0, 1, 0, 0, 0, 0, 0),
    "nm": (0, 1, 0, 0, 0, 0, 0),
    "s": (0, 0, 1, 0, 0, 0, 0),
    "ms": (0, 0, 1, 0, 0, 0, 0),
    "min": (0, 0, 1, 0, 0, 0, 0),
    "h": (0, 0, 1, 0, 0, 0, 0),
    "hz": (0, 0, -1, 0, 0, 0, 0),
    "a": (0, 0, 0, 1, 0, 0, 0),
    "k": (0, 0, 0, 0, 1, 0, 0),
    "mol": (0, 0, 0, 0, 0, 1, 0),
    "n": (1, 1, -2, 0, 0, 0, 0),
    "j": (1, 2, -2, 0, 0, 0, 0),
    "w": (1, 2, -3, 0, 0, 0, 0),
    "kw": (1, 2, -3, 0, 0, 0, 0),
    "mw": (1, 2, -3, 0, 0, 0, 0),
    "pa": (1, -1, -2, 0, 0, 0, 0),
    "kpa": (1, -1, -2, 0, 0, 0, 0),
    "mpa": (1, -1, -2, 0, 0, 0, 0),
    "v": (1, 2, -3, -1, 0, 0, 0),
    "mv": (1, 2, -3, -1, 0, 0, 0),
    "ohm": (1, 2, -3, -2, 0, 0, 0),
}


def parse_unit_dim(unit_str: str) -> tuple[int, ...] | None:
    s = re.sub(r"\s+", "", (unit_str or "").strip()).lower()
    if not s or s == "unreported":
        return None
    if s in UNIT_DIMS:
        return UNIT_DIMS[s]
    # Simple numerator/denominator splitting e.g. J/s, N/m^2, kg*m/s^2
    parts = s.split("/")
    if len(parts) > 2:
        return None
    vec = [0] * 7

    def add_term(expr: str, sign: int) -> bool:
        for tok in expr.split("*"):
            if not tok:
                continue
            m = re.match(r"^([a-z%]+)(?:\^(-?\d+))?$", tok)
            if not m or m.group(1) not in UNIT_DIMS:
                return False
            exp = int(m.group(2) or "1") * sign
            base_v = UNIT_DIMS[m.group(1)]
            for i in range(7):
                vec[i] += base_v[i] * exp
        return True

    if not add_term(parts[0], 1):
        return None
    if len(parts) == 2 and not add_term(parts[1], -1):
        return None
    return tuple(vec)


def check_dimensional_consistency(lhs_unit: str, rhs_unit: str) -> dict[str, Any]:
    dv1, dv2 = parse_unit_dim(lhs_unit), parse_unit_dim(rhs_unit)
    if dv1 is None or dv2 is None:
        return {"status": "unverified_unit", "lhs_unit": lhs_unit, "rhs_unit": rhs_unit}
    return {
        "status": "dimensionally_consistent" if dv1 == dv2 else "dimensional_mismatch",
        "lhs_unit": lhs_unit,
        "rhs_unit": rhs_unit,
        "lhs_si_vec": list(dv1),
        "rhs_si_vec": list(dv2),
    }


def safe_eval_ast(expr: str, env: dict[str, float]) -> float:
    tree = ast.parse(expr, mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in env:
                return float(env[node.id])
            if node.id in SAFE_CONSTS:
                return float(SAFE_CONSTS[node.id])
            raise KeyError(f"Unbound variable '{node.id}'")
        if isinstance(node, ast.BinOp) and type(node.op) in SAFE_BINOPS:
            return float(SAFE_BINOPS[type(node.op)](_eval(node.left), _eval(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in SAFE_UNARYOPS:
            return float(SAFE_UNARYOPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in SAFE_FUNCS and not node.keywords:
            return float(SAFE_FUNCS[node.func.id](*[_eval(a) for a in node.args]))
        raise ValueError(f"Unsupported AST node: {type(node).__name__}")

    return _eval(tree)


def run_symbolic_check(check: dict[str, Any]) -> dict[str, Any]:
    lhs = str(check.get("lhs_expr") or "").strip()
    rhs = str(check.get("rhs_expr") or "").strip()
    if not lhs or not rhs:
        return {**check, "symbolic_status": "insufficient_inputs"}
    if sp is None:
        return {**check, "symbolic_status": "sympy_unavailable"}
    try:
        e1 = sp.sympify(lhs.replace("^", "**"))
        e2 = sp.sympify(rhs.replace("^", "**"))
        diff = sp.simplify(e1 - e2)
        eq = diff == 0
        return {
            **check,
            "symbolic_status": "equivalent" if eq else "not_equivalent",
            "simplified_diff": str(diff),
            "free_symbols": sorted(str(s) for s in (e1.free_symbols | e2.free_symbols)),
        }
    except Exception as exc:
        return {**check, "symbolic_status": "parse_error", "reason": str(exc)}


def run_numerical_check(check: dict[str, Any]) -> dict[str, Any]:
    expr = str(check.get("python_expr") or "").strip()
    bindings = check.get("variable_bindings") or {}
    reported = check.get("reported_value")

    if not expr:
        return {**check, "verification_status": "insufficient_inputs", "reason": "No expression provided; refusing to fabricate missing formula."}

    missing_vars = [k for k, v in bindings.items() if v is None or v == "" or v == "unreported"]
    if missing_vars:
        return {**check, "verification_status": "insufficient_inputs", "reason": f"Missing operand(s) {missing_vars}; never substituting 0."}

    try:
        numeric_env = {k: float(v) for k, v in bindings.items()}
        computed = safe_eval_ast(expr, numeric_env)
    except Exception as exc:
        return {**check, "verification_status": "insufficient_inputs", "reason": f"Cannot evaluate expression safely: {exc}"}

    out = {**check, "computed_value": computed}
    if check.get("lhs_unit") and check.get("rhs_unit"):
        out["dimensional_check"] = check_dimensional_consistency(str(check["lhs_unit"]), str(check["rhs_unit"]))
        if out["dimensional_check"]["status"] == "dimensional_mismatch":
            out["verification_status"] = "dimensional_mismatch"
            return out

    if isinstance(reported, (int, float)):
        abs_err = abs(computed - float(reported))
        rel_err = abs_err / max(abs(float(reported)), 1e-12)
        same_oom = (computed == 0 and reported == 0) or (
            computed != 0 and reported != 0 and abs(math.log10(abs(computed)) - math.log10(abs(float(reported)))) < 0.5
        )
        out["abs_error"] = round(abs_err, 8)
        out["rel_error"] = round(rel_err, 8)
        out["order_of_magnitude_match"] = bool(same_oom)
        out["verification_status"] = "verified_match" if rel_err <= 0.02 else "mismatch_detected"
    else:
        out["verification_status"] = "computed_no_reported_baseline"
    return out


def discover_case_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/input/case.json"), Path("/app/input/case.json"), Path("input/case.json"), Path("case.json")):
        if cand.exists():
            return cand
    return None


def discover_extracted_json(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    for cand in (Path("/app/work/formulas_extracted.json"), Path("work/formulas_extracted.json")):
        if cand.exists():
            return cand
    return None


def discover_out_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    if Path("/app/output").is_dir() or (Path("/app").is_dir() and os.access("/app", os.W_OK)):
        return Path("/app/output")
    return Path("output")


def build_result(case_json_path: Path | None, extracted_json_path: Path, draft_path: Path | None, out_dir: Path) -> dict[str, Any]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8")) if (case_json_path and case_json_path.exists()) else {}
    extracted = json.loads(extracted_json_path.read_text(encoding="utf-8"))
    missing_branch = bool(extracted.get("missing_math_branch", False))
    paras = extracted.get("paragraphs", [])
    contract = case_data.get("output_contract", {})
    uses_answered = isinstance(contract, dict) and "answered" in str(contract.get("status", ""))

    if draft_path and draft_path.exists():
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        formulas = draft.get("formulas", extracted.get("formulas", []))
        var_table = draft.get("variable_table", [])
        derivations = draft.get("derivation_steps", [])
        raw_checks = draft.get("numerical_checks", [])
        sym_checks = [run_symbolic_check(sc) for sc in draft.get("symbolic_checks", [])]
        reported_metrics = draft.get("reported_metrics_verified", extracted.get("reported_metrics_in_text", []))
        uncertainties = list(draft.get("uncertainties", []))
        status_override = draft.get("status")
        status_reason_override = draft.get("status_reason")
    else:
        formulas = extracted.get("formulas", [])
        var_table = []
        for f in formulas:
            cleaned = re.sub(r"\\[a-zA-Z]+", " ", f.get("latex", ""))
            for sym in sorted(set(re.findall(r"\b[A-Za-z]\b", cleaned))):
                if not any(v["symbol"] == sym for v in var_table):
                    var_table.append({
                        "symbol": sym,
                        "meaning": "Unreported in extracted snippet; verify against full text.",
                        "unit": "unreported",
                        "domain_or_range": "unreported",
                        "definition_source": "unreported",
                        "locator": f.get("locator", ""),
                        "verbatim_excerpt": "",
                    })
        derivations = []
        raw_checks = []
        sym_checks = []
        reported_metrics = extracted.get("reported_metrics_in_text", [])
        uncertainties = []
        status_override = None
        status_reason_override = None

    numerical_checks = [run_numerical_check(c) for c in raw_checks]
    if missing_branch:
        uncertainties.append({
            "issue_type": "missing_formula_or_raw_data",
            "description": "Snapshot lacks formula expressions or recalculable raw data; reported partial status without reverse-engineering formulas or zero-filling unknowns.",
        })
        if not numerical_checks:
            numerical_checks.append({
                "check_id": "NC-MISSING-BRANCH",
                "formula_id": "none",
                "verification_status": "insufficient_inputs",
                "reason": "Missing formula expressions or raw data in snapshot.",
            })

    claims: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for f in formulas:
        claims.append({"kind": "extracted_formula", "evidence": f["latex"], "source_id": f["source_id"], "location": f["locator"]})
        evidence.append({"element_id": f["formula_id"], "source_id": f["source_id"], "locator": f["locator"], "verbatim_excerpt": f["latex"]})
    if not claims and paras:
        claims.append({"kind": "cannot_determine", "evidence": paras[0]["text"][:220], "source_id": "input_text", "location": paras[0]["paragraph_id"]})
        evidence.append({"element_id": paras[0]["paragraph_id"], "source_id": "input_text", "locator": paras[0]["paragraph_id"], "verbatim_excerpt": paras[0]["text"][:220]})

    if missing_branch:
        status = status_override or "partial"
        status_reason = status_reason_override or "Source snapshot lacks formula expressions or recalculable raw data; verified available metrics/context only."
    elif any(c.get("verification_status") in ("mismatch_detected", "dimensional_mismatch") for c in numerical_checks):
        status = status_override or "partial"
        status_reason = status_reason_override or "Parsed formulas and detected numerical/dimensional mismatch requiring review."
    else:
        status = status_override or ("answered" if uses_answered else "answered")
        status_reason = status_reason_override or f"Parsed {len(formulas)} formula(s), mapped {len(var_table)} variable(s), and executed {len(numerical_checks)} check(s)."

    res = {
        "case_id": str(case_data.get("case_id") or extracted.get("case_id") or ""),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "missing_math_branch": missing_branch,
            "sympy_enabled": sp is not None,
            "formulas": formulas,
            "variable_table": var_table,
            "derivation_steps": derivations,
            "symbolic_checks": sym_checks,
            "numerical_checks": numerical_checks,
            "reported_metrics_verified": reported_metrics,
        },
        "claims": claims,
        "evidence": evidence,
        "uncertainties": uncertainties,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify formula math with SymPy/AST/dimensions and write result.json (V2).")
    parser.add_argument("--case-json", type=Path, default=None)
    parser.add_argument("--extracted-json", type=Path, default=None)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()

    case_p = discover_case_json(args.case_json)
    ext_p = discover_extracted_json(args.extracted_json)
    out_dir = discover_out_dir(args.out_dir)
    if not ext_p:
        raise FileNotFoundError("Could not find formulas_extracted.json; run parse_mathml_and_tex.py first.")

    res = build_result(case_p, ext_p, args.draft, out_dir)
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "out": str(out_dir / "result.json"), "formulas": len(res["result"]["formulas"]), "sympy": res["result"]["sympy_enabled"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
