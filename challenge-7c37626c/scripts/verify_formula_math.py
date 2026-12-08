#!/usr/bin/env python3
"""
SymPy + Pure-Stdlib AST symbolic, SI [M,L,T,I,Theta,N,J] dimensional analyzer,
boundary/asymptotic limit checker, and step-by-step sign/factor auditor (V3)
for challenge-7c37626c (Formula Parsing & Mathematical Reasoning).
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
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
}
SAFE_UNARYOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
SAFE_FUNCS = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "exp": math.exp, "log": math.log, "ln": math.log, "log10": math.log10,
    "sqrt": math.sqrt, "abs": abs,
}
SAFE_CONSTS = {"pi": math.pi, "e": math.e}
SI_AXES = ["M", "L", "T", "I", "Theta", "N", "J"]

# Base SI dimensions: (M=kg, L=m, T=s, I=A, Theta=K, N=mol, J=cd)
UNIT_DIMS: dict[str, tuple[int, ...]] = {
    "dimensionless": (0, 0, 0, 0, 0, 0, 0), "1": (0, 0, 0, 0, 0, 0, 0), "%": (0, 0, 0, 0, 0, 0, 0),
    "rad": (0, 0, 0, 0, 0, 0, 0), "sr": (0, 0, 0, 0, 0, 0, 0),
    "kg": (1, 0, 0, 0, 0, 0, 0), "g": (1, 0, 0, 0, 0, 0, 0), "mg": (1, 0, 0, 0, 0, 0, 0), "ug": (1, 0, 0, 0, 0, 0, 0),
    "m": (0, 1, 0, 0, 0, 0, 0), "km": (0, 1, 0, 0, 0, 0, 0), "cm": (0, 1, 0, 0, 0, 0, 0), "mm": (0, 1, 0, 0, 0, 0, 0),
    "um": (0, 1, 0, 0, 0, 0, 0), "μm": (0, 1, 0, 0, 0, 0, 0), "nm": (0, 1, 0, 0, 0, 0, 0),
    "s": (0, 0, 1, 0, 0, 0, 0), "ms": (0, 0, 1, 0, 0, 0, 0), "us": (0, 0, 1, 0, 0, 0, 0), "ns": (0, 0, 1, 0, 0, 0, 0),
    "min": (0, 0, 1, 0, 0, 0, 0), "h": (0, 0, 1, 0, 0, 0, 0),
    "hz": (0, 0, -1, 0, 0, 0, 0), "khz": (0, 0, -1, 0, 0, 0, 0), "mhz": (0, 0, -1, 0, 0, 0, 0),
    "a": (0, 0, 0, 1, 0, 0, 0), "ma": (0, 0, 0, 1, 0, 0, 0), "ua": (0, 0, 0, 1, 0, 0, 0),
    "k": (0, 0, 0, 0, 1, 0, 0), "mol": (0, 0, 0, 0, 0, 1, 0), "mmol": (0, 0, 0, 0, 0, 1, 0), "cd": (0, 0, 0, 0, 0, 0, 1),
    "l": (0, 3, 0, 0, 0, 0, 0), "ml": (0, 3, 0, 0, 0, 0, 0),
    "n": (1, 1, -2, 0, 0, 0, 0), "kn": (1, 1, -2, 0, 0, 0, 0),
    "j": (1, 2, -2, 0, 0, 0, 0), "kj": (1, 2, -2, 0, 0, 0, 0), "mj": (1, 2, -2, 0, 0, 0, 0), "ev": (1, 2, -2, 0, 0, 0, 0),
    "w": (1, 2, -3, 0, 0, 0, 0), "kw": (1, 2, -3, 0, 0, 0, 0), "mw": (1, 2, -3, 0, 0, 0, 0),
    "pa": (1, -1, -2, 0, 0, 0, 0), "kpa": (1, -1, -2, 0, 0, 0, 0), "mpa": (1, -1, -2, 0, 0, 0, 0),
    "bar": (1, -1, -2, 0, 0, 0, 0), "atm": (1, -1, -2, 0, 0, 0, 0),
    "v": (1, 2, -3, -1, 0, 0, 0), "mv": (1, 2, -3, -1, 0, 0, 0), "kv": (1, 2, -3, -1, 0, 0, 0),
    "c": (0, 0, 1, 1, 0, 0, 0), "f": (-1, -2, 4, 2, 0, 0, 0), "ohm": (1, 2, -3, -2, 0, 0, 0), "t": (1, 0, -2, -1, 0, 0, 0),
}


def parse_unit_dim(unit_str: str) -> tuple[int, ...] | None:
    s = re.sub(r"\s+", "", (unit_str or "").strip()).lower()
    for ch, rep in (("·", "*"), ("²", "^2"), ("³", "^3"), ("⁻¹", "^-1"), ("⁻²", "^-2"), ("⁻³", "^-3")):
        s = s.replace(ch, rep)
    if not s or s == "unreported":
        return None
    if s in UNIT_DIMS:
        return UNIT_DIMS[s]

    # Recursive unit expression parser supporting parentheses, *, /, ^
    tokens = re.findall(r"[A-Za-zμΩ%]+|\^|[+\-]?\d+|[*()/]", s)
    if not tokens:
        return None
    pos = [0]

    def parse_expr() -> tuple[int, ...] | None:
        vec = parse_term()
        if vec is None:
            return None
        while pos[0] < len(tokens) and tokens[pos[0]] in ("*", "/"):
            op = tokens[pos[0]]
            pos[0] += 1
            rhs = parse_term()
            if rhs is None:
                return None
            vec = tuple(a + b if op == "*" else a - b for a, b in zip(vec, rhs))
        return vec

    def parse_term() -> tuple[int, ...] | None:
        if pos[0] >= len(tokens):
            return None
        tok = tokens[pos[0]]
        if tok == "(":
            pos[0] += 1
            base = parse_expr()
            if base is None or pos[0] >= len(tokens) or tokens[pos[0]] != ")":
                return None
            pos[0] += 1
        elif tok in UNIT_DIMS:
            base = UNIT_DIMS[tok]
            pos[0] += 1
        else:
            return None
        if pos[0] < len(tokens) and tokens[pos[0]] == "^":
            pos[0] += 1
            if pos[0] >= len(tokens) or not re.match(r"^[+\-]?\d+$", tokens[pos[0]]):
                return None
            exp = int(tokens[pos[0]])
            pos[0] += 1
            base = tuple(v * exp for v in base)
        return base

    res = parse_expr()
    return res if pos[0] == len(tokens) else None


def check_dimensional_consistency(lhs_unit: str, rhs_unit: str) -> dict[str, Any]:
    dv1, dv2 = parse_unit_dim(lhs_unit), parse_unit_dim(rhs_unit)
    if dv1 is None or dv2 is None:
        return {"status": "unverified_unit", "lhs_unit": lhs_unit, "rhs_unit": rhs_unit}
    return {
        "status": "dimensionally_consistent" if dv1 == dv2 else "dimensional_mismatch",
        "lhs_unit": lhs_unit,
        "rhs_unit": rhs_unit,
        "si_axes": SI_AXES,
        "lhs_si_vec": list(dv1),
        "rhs_si_vec": list(dv2),
    }


def _extract_const_number(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        inner = _extract_const_number(node.operand)
        if inner is not None:
            return -inner if isinstance(node.op, ast.USub) else inner
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        num, den = _extract_const_number(node.left), _extract_const_number(node.right)
        if num is not None and den is not None and abs(den) > 1e-12:
            return num / den
    return None


def infer_expr_dimension(expr: str, var_units: dict[str, str]) -> dict[str, Any]:
    """Infer 7-axis SI dimension [M,L,T,I,Theta,N,J] across an AST expression, catching inhomogeneous sums."""
    zero = (0, 0, 0, 0, 0, 0, 0)
    errors: list[str] = []
    tree = ast.parse(expr.replace("^", "**"), mode="eval")

    def _dim(node: ast.AST) -> tuple[int, ...] | None:
        if isinstance(node, ast.Expression):
            return _dim(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return zero
        if isinstance(node, ast.Name):
            if node.id in SAFE_CONSTS:
                return zero
            u = var_units.get(node.id)
            return parse_unit_dim(u) if u else None
        if isinstance(node, ast.UnaryOp):
            return _dim(node.operand)
        if isinstance(node, ast.BinOp):
            dl, dr = _dim(node.left), _dim(node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)):
                if dl is None or dr is None:
                    return None
                if dl != dr:
                    errors.append(f"dimensional_inhomogeneity_in_sum: {list(dl)} vs {list(dr)}")
                    return None
                return dl
            if isinstance(node.op, ast.Mult):
                return tuple(a + b for a, b in zip(dl, dr)) if (dl is not None and dr is not None) else None
            if isinstance(node.op, ast.Div):
                return tuple(a - b for a, b in zip(dl, dr)) if (dl is not None and dr is not None) else None
            if isinstance(node.op, ast.Pow):
                if dr is not None and dr != zero:
                    errors.append(f"non_dimensionless_exponent: {list(dr)}")
                    return None
                if dl is None:
                    return None
                p = _extract_const_number(node.right)
                if p is not None:
                    scaled = [v * p for v in dl]
                    if all(abs(x - round(x)) < 1e-9 for x in scaled):
                        return tuple(int(round(x)) for x in scaled)
                    errors.append(f"fractional_dimension_power: {scaled}")
                    return None
                return dl if dl == zero else None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = node.func.id
            if len(node.args) != 1:
                return None
            da = _dim(node.args[0])
            if da is None:
                return None
            if fn == "abs":
                return da
            if fn == "sqrt":
                if any(v % 2 != 0 for v in da):
                    errors.append(f"odd_sqrt_dimension: {list(da)}")
                    return None
                return tuple(v // 2 for v in da)
            if fn in ("exp", "log", "ln", "log10", "sin", "cos", "tan"):
                if da != zero:
                    errors.append(f"non_dimensionless_transcendental_arg ({fn}): {list(da)}")
                    return None
                return zero
        return None

    res_dim = _dim(tree)
    if errors:
        return {"status": "dimensional_inhomogeneity", "si_axes": SI_AXES, "dim_vec": list(res_dim) if res_dim else None, "errors": errors}
    if res_dim is None:
        return {"status": "unverified_unit", "si_axes": SI_AXES, "dim_vec": None, "errors": []}
    return {"status": "dimensionally_consistent", "si_axes": SI_AXES, "dim_vec": list(res_dim), "errors": []}


def safe_eval_ast(expr: str, env: dict[str, float]) -> float:
    tree = ast.parse(expr.replace("^", "**"), mode="eval")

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


def _extract_free_symbols(expr: str) -> list[str]:
    tree = ast.parse(expr.replace("^", "**"), mode="eval")
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    return sorted(n for n in names if n not in SAFE_CONSTS and n not in SAFE_FUNCS)


def _stdlib_compare_exprs(lhs: str, rhs: str, expected_scale: float = 1.0) -> dict[str, Any]:
    syms = sorted(set(_extract_free_symbols(lhs)) | set(_extract_free_symbols(rhs)))
    probe_seeds = [1.37, 2.71, 3.19, 4.63, 5.89]
    diffs: list[float] = []
    ratios: list[float] = []
    for k, seed in enumerate(probe_seeds):
        env = {sym: seed + 0.41 * idx + 0.13 * k for idx, sym in enumerate(syms)}
        v1 = safe_eval_ast(lhs, env)
        v2 = safe_eval_ast(rhs, env)
        diffs.append(v2 - expected_scale * v1)
        if abs(v1) > 1e-12:
            ratios.append(v2 / v1)
    if all(abs(d) <= 1e-7 * max(1.0, abs(expected_scale)) for d in diffs):
        return {"symbolic_status": "equivalent", "method": "stdlib_numeric_probe", "free_symbols": syms}
    if ratios and len(ratios) == len(probe_seeds):
        r0 = ratios[0]
        if all(abs(r - r0) <= 1e-6 * max(1.0, abs(r0)) for r in ratios):
            if abs(r0 + expected_scale) <= 1e-6:
                return {"symbolic_status": "not_equivalent", "method": "stdlib_numeric_probe", "free_symbols": syms, "sign_flip_detected": True, "detected_ratio": round(r0, 6)}
            return {"symbolic_status": "not_equivalent", "method": "stdlib_numeric_probe", "free_symbols": syms, "factor_conservation_error": True, "detected_ratio": round(r0, 6)}
    return {"symbolic_status": "not_equivalent", "method": "stdlib_numeric_probe", "free_symbols": syms}


def run_symbolic_check(check: dict[str, Any], allow_sympy: bool = True) -> dict[str, Any]:
    lhs = str(check.get("lhs_expr") or "").strip()
    rhs = str(check.get("rhs_expr") or "").strip()
    if not lhs or not rhs:
        return {**check, "symbolic_status": "insufficient_inputs"}
    if sp is not None and allow_sympy:
        try:
            e1 = sp.sympify(lhs.replace("^", "**"))
            e2 = sp.sympify(rhs.replace("^", "**"))
            diff = sp.simplify(e1 - e2)
            eq = diff == 0
            extra: dict[str, Any] = {}
            if not eq:
                if sp.simplify(e1 + e2) == 0:
                    extra["sign_flip_detected"] = True
                    extra["detected_ratio"] = -1.0
                elif e1 != 0:
                    ratio = sp.simplify(e2 / e1)
                    if ratio.is_number:
                        extra["factor_conservation_error"] = True
                        extra["detected_ratio"] = float(ratio.evalf())
            return {
                **check,
                "symbolic_status": "equivalent" if eq else "not_equivalent",
                "method": "sympy",
                "simplified_diff": str(diff),
                "free_symbols": sorted(str(s) for s in (e1.free_symbols | e2.free_symbols)),
                **extra,
            }
        except Exception:
            pass
    try:
        res = _stdlib_compare_exprs(lhs, rhs)
        return {**check, **res}
    except Exception as exc:
        return {**check, "symbolic_status": "parse_error", "reason": str(exc)}


def audit_derivation_steps(steps: list[dict[str, Any]], allow_sympy: bool = True) -> list[dict[str, Any]]:
    audited: list[dict[str, Any]] = []
    for st in steps:
        prev_e = str(st.get("prev_expr") or "").strip()
        next_e = str(st.get("next_expr") or "").strip()
        if not prev_e or not next_e:
            audited.append({**st, "audit_status": "descriptive_only"})
            continue
        expected_scale = float(st.get("expected_scale", 1.0))
        if abs(expected_scale - 1.0) < 1e-9:
            chk = run_symbolic_check({"lhs_expr": prev_e, "rhs_expr": next_e}, allow_sympy=allow_sympy)
        else:
            chk = run_symbolic_check({"lhs_expr": f"({expected_scale})*({prev_e})", "rhs_expr": next_e}, allow_sympy=allow_sympy)
        if chk.get("symbolic_status") == "equivalent":
            audit_status = "conservation_verified"
        elif chk.get("sign_flip_detected"):
            audit_status = "sign_flip_detected"
        elif chk.get("factor_conservation_error"):
            audit_status = "factor_conservation_error"
        else:
            audit_status = "term_or_algebraic_error"
        audited.append({**st, "audit_status": audit_status, "symbolic_audit": chk})
    return audited


def check_boundary_limits(limit_checks: list[dict[str, Any]], allow_sympy: bool = True) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for lc in limit_checks:
        expr = str(lc.get("python_expr") or "").strip()
        var = str(lc.get("var") or "x").strip()
        target = str(lc.get("target") or "0+").strip()
        expected = lc.get("expected")
        bindings = {k: float(v) for k, v in (lc.get("variable_bindings") or {}).items() if v is not None}
        if not expr:
            results.append({**lc, "limit_status": "insufficient_inputs"})
            continue

        computed: Any = None
        method = "stdlib_asymptotic_probe"
        if sp is not None and allow_sympy:
            try:
                sym = sp.Symbol(var)
                se = sp.sympify(expr.replace("^", "**")).subs({sp.Symbol(k): v for k, v in bindings.items() if k != var})
                if target in ("0+", "0"):
                    lim_val = sp.limit(se, sym, 0, "+")
                elif target == "0-":
                    lim_val = sp.limit(se, sym, 0, "-")
                elif target in ("inf", "+inf", "oo"):
                    lim_val = sp.limit(se, sym, sp.oo)
                elif target in ("-inf", "-oo"):
                    lim_val = sp.limit(se, sym, -sp.oo)
                else:
                    lim_val = sp.limit(se, sym, float(target))
                if not lim_val.has(sp.Limit):
                    method = "sympy"
                    if lim_val == sp.oo:
                        computed = "inf"
                    elif lim_val == -sp.oo:
                        computed = "-inf"
                    elif lim_val.is_number:
                        computed = round(float(lim_val.evalf()), 8)
            except Exception:
                computed = None

        if computed is None:
            pts = (
                [1e-3, 1e-6, 1e-9] if target in ("0+", "0") else
                [-1e-3, -1e-6, -1e-9] if target == "0-" else
                [1e3, 1e6, 1e9] if target in ("inf", "+inf", "oo") else
                [-1e3, -1e6, -1e9] if target in ("-inf", "-oo") else
                [float(target) + 1e-4, float(target) + 1e-7, float(target) + 1e-9]
            )
            vals: list[float] = []
            for p in pts:
                try:
                    vals.append(safe_eval_ast(expr, {**bindings, var: p}))
                except Exception:
                    vals = []
                    break
            if len(vals) == 3 and all(math.isfinite(v) for v in vals):
                d1 = vals[1] - vals[0]
                d2 = vals[2] - vals[1]
                if abs(vals[2]) > 1e6 and abs(vals[2]) > 10 * abs(vals[1]):
                    computed = "inf" if vals[2] > 0 else "-inf"
                elif abs(d2) <= 1e-4 * max(1.0, abs(vals[2])) and (abs(d1) <= 1e-9 or abs(d2) < 0.25 * abs(d1)):
                    computed = round(vals[2], 6)
                elif d1 > 0.5 and (d2 >= 0.9 * d1 or abs(d2 - d1) <= 0.1 * max(1.0, abs(d1))):
                    computed = "inf"
                elif d1 < -0.5 and (d2 <= 0.9 * d1 or abs(d2 - d1) <= 0.1 * max(1.0, abs(d1))):
                    computed = "-inf"
                else:
                    computed = "indeterminate"
            else:
                computed = "indeterminate"

        ok = False
        if expected == "finite":
            ok = isinstance(computed, (int, float))
        elif expected == "diverges":
            ok = computed in ("inf", "-inf")
        elif isinstance(expected, (int, float)) and isinstance(computed, (int, float)):
            ok = abs(float(computed) - float(expected)) <= float(lc.get("tol", 1e-3)) * max(1.0, abs(float(expected)))
        else:
            ok = str(computed) == str(expected)

        results.append({**lc, "computed_limit": computed, "method": method, "limit_status": "verified_limit" if ok else "limit_mismatch"})
    return results


def run_numerical_check(check: dict[str, Any]) -> dict[str, Any]:
    expr = str(check.get("python_expr") or "").strip()
    bindings = check.get("variable_bindings") or {}
    reported = check.get("reported_value")

    if not expr:
        return {**check, "verification_status": "insufficient_inputs", "reason": "No expression provided; refusing to fabricate missing formula."}

    missing_vars = [k for k, v in bindings.items() if v is None or v == "" or v == "unreported"]
    if missing_vars:
        return {**check, "verification_status": "insufficient_inputs", "reason": f"Missing operand(s) {missing_vars}; never substituting 0."}

    out = {**check}
    # Full AST dimensional check when variable_units are provided
    var_units = check.get("variable_units")
    if isinstance(var_units, dict) and var_units:
        ast_dim = infer_expr_dimension(expr, {str(k): str(v) for k, v in var_units.items()})
        out["ast_dimensional_check"] = ast_dim
        if ast_dim["status"] == "dimensional_inhomogeneity":
            out["verification_status"] = "dimensional_mismatch"
            return out
        if check.get("lhs_unit") and ast_dim.get("dim_vec") is not None:
            lhs_dv = parse_unit_dim(str(check["lhs_unit"]))
            if lhs_dv is not None and list(lhs_dv) != ast_dim["dim_vec"]:
                out["dimensional_check"] = {"status": "dimensional_mismatch", "lhs_si_vec": list(lhs_dv), "rhs_si_vec": ast_dim["dim_vec"]}
                out["verification_status"] = "dimensional_mismatch"
                return out

    if check.get("lhs_unit") and check.get("rhs_unit"):
        out["dimensional_check"] = check_dimensional_consistency(str(check["lhs_unit"]), str(check["rhs_unit"]))
        if out["dimensional_check"]["status"] == "dimensional_mismatch":
            out["verification_status"] = "dimensional_mismatch"
            return out

    try:
        numeric_env = {k: float(v) for k, v in bindings.items()}
        computed = safe_eval_ast(expr, numeric_env)
    except Exception as exc:
        return {**out, "verification_status": "insufficient_inputs", "reason": f"Cannot evaluate expression safely: {exc}"}

    out["computed_value"] = computed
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

    if draft_path and draft_path.exists():
        src = json.loads(draft_path.read_text(encoding="utf-8"))
    else:
        src = extracted

    formulas = src.get("formulas", extracted.get("formulas", []))
    var_table = src.get("variable_table", src.get("variable_definitions", []))
    if not var_table and formulas:
        prose_by_sym = {b["symbol"]: b for b in extracted.get("prose_variable_bindings", []) if isinstance(b, dict)}
        for f in formulas:
            syms = f.get("normalized", {}).get("symbols") or sorted(set(re.findall(r"\b[A-Za-z]\b", re.sub(r"\\[a-zA-Z]+", " ", f.get("latex", "")))))
            for sym in syms:
                if not any(v.get("symbol") == sym for v in var_table):
                    pb = prose_by_sym.get(sym)
                    var_table.append({
                        "symbol": sym,
                        "meaning": f"Value {pb['value']} {pb['unit']}" if pb else "Unreported in extracted snippet; verify against full text.",
                        "unit": pb["unit"] if pb else "unreported",
                        "domain_or_range": "unreported",
                        "definition_source": pb["definition_source"] if pb else "unreported",
                        "locator": pb["locator"] if pb else f.get("locator", ""),
                        "verbatim_excerpt": pb["verbatim_excerpt"] if pb else "",
                    })

    derivations = audit_derivation_steps(src.get("derivation_steps", []))
    sym_checks = [run_symbolic_check(sc) for sc in src.get("symbolic_checks", [])]
    numerical_checks = [run_numerical_check(c) for c in src.get("numerical_checks", [])]
    limit_checks = check_boundary_limits(src.get("limit_checks", []))
    reported_metrics = src.get("reported_metrics_verified", extracted.get("reported_metrics_in_text", []))
    uncertainties = list(src.get("uncertainties", []))
    status_override = src.get("status") if (draft_path and draft_path.exists()) else None
    status_reason_override = src.get("status_reason") if (draft_path and draft_path.exists()) else None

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

    has_num_issue = any(c.get("verification_status") in ("mismatch_detected", "dimensional_mismatch", "insufficient_inputs") for c in numerical_checks)
    has_sym_issue = any(c.get("symbolic_status") in ("not_equivalent", "parse_error") for c in sym_checks)
    has_step_issue = any(d.get("audit_status") in ("sign_flip_detected", "factor_conservation_error", "term_or_algebraic_error") for d in derivations)
    has_lim_issue = any(lc.get("limit_status") == "limit_mismatch" for lc in limit_checks)

    for c in numerical_checks:
        if c.get("verification_status") in ("mismatch_detected", "dimensional_mismatch", "insufficient_inputs"):
            uncertainties.append({"issue_type": c["verification_status"], "description": f"Numerical/dimensional check {c.get('check_id', '')} flagged {c['verification_status']}."})
    for d in derivations:
        if d.get("audit_status") in ("sign_flip_detected", "factor_conservation_error", "term_or_algebraic_error"):
            uncertainties.append({"issue_type": d["audit_status"], "description": f"Derivation step {d.get('step_id', '')} flagged {d['audit_status']}."})
    for lc in limit_checks:
        if lc.get("limit_status") == "limit_mismatch":
            uncertainties.append({"issue_type": "limit_mismatch", "description": f"Boundary limit for {lc.get('var')}->{lc.get('target')} got {lc.get('computed_limit')} vs {lc.get('expected')}."})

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
    elif has_num_issue or has_sym_issue or has_step_issue or has_lim_issue:
        status = status_override or "partial"
        status_reason = status_reason_override or "Parsed formulas and detected dimensional, symbolic, sign/factor, boundary-limit, or missing-input issues requiring review."
    else:
        status = status_override or "success"
        status_reason = status_reason_override or f"Parsed {len(formulas)} formula(s), mapped {len(var_table)} variable(s), and verified {len(numerical_checks)} check(s)."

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
            "limit_checks": limit_checks,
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
    parser = argparse.ArgumentParser(description="Verify formula math with SymPy/AST/SI dimensions/limits and write result.json (V3).")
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
