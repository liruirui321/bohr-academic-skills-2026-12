#!/usr/bin/env python3
"""SymPy + Pure-Stdlib AST symbolic, SI [M,L,T,I,Theta,N,J] dimensional, limit, and step auditor for challenge-7c37626c."""

from __future__ import annotations
import argparse, ast, json, math, operator, re
from pathlib import Path
from typing import Any
from math_common import apply_output_contract, discover_case_json, discover_out_dir, discover_work_file, load_json_safe, write_json

try:
    import sympy as sp  # type: ignore
except ImportError:  # pragma: no cover
    sp = None

SAFE_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}
SAFE_UNARYOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
SAFE_FUNCS = {"sin": math.sin, "cos": math.cos, "tan": math.tan, "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh, "asin": math.asin, "acos": math.acos, "atan": math.atan, "exp": math.exp, "log": math.log, "ln": math.log, "log10": math.log10, "sqrt": math.sqrt, "abs": abs}
SAFE_CONSTS, SI_AXES = {"pi": math.pi, "e": math.e}, ["M", "L", "T", "I", "Theta", "N", "J"]
UNIT_DIMS: dict[str, tuple[int, ...]] = {
    **{k: (0, 0, 0, 0, 0, 0, 0) for k in ("dimensionless", "1", "%", "rad", "sr", "deg", "db", "ppm")},
    **{k: (1, 0, 0, 0, 0, 0, 0) for k in ("kg", "g", "mg", "ug", "µg")},
    **{k: (0, 1, 0, 0, 0, 0, 0) for k in ("m", "km", "cm", "mm", "um", "μm", "µm", "nm")},
    **{k: (0, 0, 1, 0, 0, 0, 0) for k in ("s", "ms", "us", "ns", "min", "h", "hr", "day")},
    **{k: (0, 0, -1, 0, 0, 0, 0) for k in ("hz", "khz", "mhz")}, **{k: (0, 0, 0, 1, 0, 0, 0) for k in ("a", "ma", "ua")},
    "k": (0, 0, 0, 0, 1, 0, 0), "mol": (0, 0, 0, 0, 0, 1, 0), "mmol": (0, 0, 0, 0, 0, 1, 0), "cd": (0, 0, 0, 0, 0, 0, 1),
    "l": (0, 3, 0, 0, 0, 0, 0), "ml": (0, 3, 0, 0, 0, 0, 0), "n": (1, 1, -2, 0, 0, 0, 0), "kn": (1, 1, -2, 0, 0, 0, 0),
    **{k: (1, 2, -2, 0, 0, 0, 0) for k in ("j", "kj", "mj", "ev")}, **{k: (1, 2, -3, 0, 0, 0, 0) for k in ("w", "kw", "mw")},
    **{k: (1, -1, -2, 0, 0, 0, 0) for k in ("pa", "kpa", "mpa", "bar", "atm")}, **{k: (1, 2, -3, -1, 0, 0, 0) for k in ("v", "mv", "kv")},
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
    tokens = re.findall(r"[A-Za-zμµΩ%]+|\^|[+\-]?\d+|[*()/]", s)
    if not tokens:
        return None
    pos = [0]

    def parse_expr() -> tuple[int, ...] | None:
        vec = parse_term()
        while vec is not None and pos[0] < len(tokens) and tokens[pos[0]] in ("*", "/"):
            op = tokens[pos[0]]; pos[0] += 1
            if (rhs := parse_term()) is None:
                return None
            vec = tuple(a + b if op == "*" else a - b for a, b in zip(vec, rhs))
        return vec

    def parse_term() -> tuple[int, ...] | None:
        if pos[0] >= len(tokens):
            return None
        tok = tokens[pos[0]]
        if tok == "(":
            pos[0] += 1; base = parse_expr()
            if base is None or pos[0] >= len(tokens) or tokens[pos[0]] != ")":
                return None
            pos[0] += 1
        elif tok in UNIT_DIMS:
            base = UNIT_DIMS[tok]; pos[0] += 1
        else:
            return None
        if pos[0] < len(tokens) and tokens[pos[0]] == "^":
            pos[0] += 1
            if pos[0] >= len(tokens) or not re.match(r"^[+\-]?\d+$", tokens[pos[0]]):
                return None
            exp = int(tokens[pos[0]]); pos[0] += 1; base = tuple(v * exp for v in base)
        return base

    res = parse_expr()
    return res if pos[0] == len(tokens) else None


def check_dimensional_consistency(lhs_unit: str, rhs_unit: str) -> dict[str, Any]:
    dv1, dv2 = parse_unit_dim(lhs_unit), parse_unit_dim(rhs_unit)
    if dv1 is None or dv2 is None:
        return {"status": "unverified_unit", "lhs_unit": lhs_unit, "rhs_unit": rhs_unit}
    return {"status": "dimensionally_consistent" if dv1 == dv2 else "dimensional_mismatch", "lhs_unit": lhs_unit, "rhs_unit": rhs_unit, "si_axes": SI_AXES, "lhs_si_vec": list(dv1), "rhs_si_vec": list(dv2)}


def _const_num(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)) and (v := _const_num(node.operand)) is not None:
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        n, d = _const_num(node.left), _const_num(node.right)
        return n / d if (n is not None and d is not None and abs(d) > 1e-12) else None
    return None


def infer_expr_dimension(expr: str, var_units: dict[str, str]) -> dict[str, Any]:
    zero, errors = (0, 0, 0, 0, 0, 0, 0), []
    try:
        tree = ast.parse((expr or "").replace("^", "**"), mode="eval")
    except SyntaxError as exc:
        return {"status": "parse_error", "si_axes": SI_AXES, "dim_vec": None, "errors": [f"syntax_error: {exc}"]}

    def _dim(node: ast.AST) -> tuple[int, ...] | None:
        if isinstance(node, ast.Expression): return _dim(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)): return zero
        if isinstance(node, ast.Name): return zero if node.id in SAFE_CONSTS else (parse_unit_dim(var_units[node.id]) if node.id in var_units else None)
        if isinstance(node, ast.UnaryOp): return _dim(node.operand)
        if isinstance(node, ast.BinOp):
            dl, dr = _dim(node.left), _dim(node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)):
                if dl is not None and dr is not None and dl != dr:
                    errors.append(f"dimensional_inhomogeneity_in_sum: {list(dl)} vs {list(dr)}"); return None
                return dl if (dl is not None and dr is not None) else None
            if isinstance(node.op, (ast.Mult, ast.Div)):
                s = 1 if isinstance(node.op, ast.Mult) else -1
                return tuple(a + s * b for a, b in zip(dl, dr)) if (dl is not None and dr is not None) else None
            if isinstance(node.op, ast.Pow):
                if dr is not None and dr != zero: errors.append(f"non_dimensionless_exponent: {list(dr)}"); return None
                if dl is None: return None
                if (p := _const_num(node.right)) is not None:
                    sc = [v * p for v in dl]
                    if all(abs(x - round(x)) < 1e-9 for x in sc): return tuple(int(round(x)) for x in sc)
                    errors.append(f"fractional_dimension_power: {sc}"); return None
                return dl if dl == zero else None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1:
            fn, da = node.func.id, _dim(node.args[0])
            if da is None: return None
            if fn == "abs": return da
            if fn == "sqrt":
                if any(v % 2 != 0 for v in da): errors.append(f"odd_sqrt_dimension: {list(da)}"); return None
                return tuple(v // 2 for v in da)
            if fn in SAFE_FUNCS:
                if da != zero: errors.append(f"non_dimensionless_transcendental_arg ({fn}): {list(da)}"); return None
                return zero
        return None

    res_dim = _dim(tree)
    if errors:
        return {"status": "dimensional_inhomogeneity", "si_axes": SI_AXES, "dim_vec": list(res_dim) if res_dim else None, "errors": errors}
    return {"status": "dimensionally_consistent" if res_dim is not None else "unverified_unit", "si_axes": SI_AXES, "dim_vec": list(res_dim) if res_dim is not None else None, "errors": []}


def safe_eval_ast(expr: str, env: dict[str, float]) -> float:
    tree = ast.parse(expr.replace("^", "**"), mode="eval")

    def _ev(n: ast.AST) -> float:
        if isinstance(n, ast.Expression): return _ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return float(n.value)
        if isinstance(n, ast.Name):
            if n.id in env: return float(env[n.id])
            if n.id in SAFE_CONSTS: return float(SAFE_CONSTS[n.id])
            raise KeyError(f"Unbound variable '{n.id}'")
        if isinstance(n, ast.BinOp) and type(n.op) in SAFE_BINOPS: return float(SAFE_BINOPS[type(n.op)](_ev(n.left), _ev(n.right)))
        if isinstance(n, ast.UnaryOp) and type(n.op) in SAFE_UNARYOPS: return float(SAFE_UNARYOPS[type(n.op)](_ev(n.operand)))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in SAFE_FUNCS and not n.keywords:
            try: return float(SAFE_FUNCS[n.func.id](*[_ev(a) for a in n.args]))
            except (ValueError, OverflowError) as exc: raise ArithmeticError(f"Math domain/range error in {n.func.id}: {exc}") from exc
        raise ValueError(f"Unsupported AST node: {type(n).__name__}")

    try: val = _ev(tree)
    except (ValueError, OverflowError) as exc:
        if "Unsupported AST node" in str(exc): raise
        raise ArithmeticError(f"Math domain/range error: {exc}") from exc
    if isinstance(val, complex) or not math.isfinite(val):
        raise ArithmeticError(f"Non-finite or complex result ({val})")
    return float(val)


def _stdlib_compare_exprs(lhs: str, rhs: str, expected_scale: float = 1.0) -> dict[str, Any]:
    syms = sorted({n.id for ex in (lhs, rhs) for n in ast.walk(ast.parse(ex.replace("^", "**"), mode="eval")) if isinstance(n, ast.Name)} - set(SAFE_CONSTS) - set(SAFE_FUNCS))
    seeds, diffs, ratios = [1.37, 2.71, 3.19, 4.63, 5.89], [], []
    for k, seed in enumerate(seeds):
        env = {sym: seed + 0.41 * i + 0.13 * k for i, sym in enumerate(syms)}
        v1, v2 = safe_eval_ast(lhs, env), safe_eval_ast(rhs, env)
        diffs.append(v2 - expected_scale * v1)
        if abs(v1) > 1e-12: ratios.append(v2 / v1)
    if all(abs(d) <= 1e-7 * max(1.0, abs(expected_scale)) for d in diffs):
        return {"symbolic_status": "equivalent", "method": "stdlib_numeric_probe", "free_symbols": syms}
    if len(ratios) == len(seeds) and all(abs(r - ratios[0]) <= 1e-6 * max(1.0, abs(ratios[0])) for r in ratios):
        key = "sign_flip_detected" if abs(ratios[0] + expected_scale) <= 1e-6 else "factor_conservation_error"
        return {"symbolic_status": "not_equivalent", "method": "stdlib_numeric_probe", "free_symbols": syms, key: True, "detected_ratio": round(ratios[0], 6)}
    return {"symbolic_status": "not_equivalent", "method": "stdlib_numeric_probe", "free_symbols": syms}


def run_symbolic_check(check: dict[str, Any], allow_sympy: bool = True) -> dict[str, Any]:
    lhs, rhs = str(check.get("lhs_expr") or "").strip(), str(check.get("rhs_expr") or "").strip()
    if not lhs or not rhs:
        return {**check, "symbolic_status": "insufficient_inputs"}
    if sp is not None and allow_sympy:
        try:
            e1, e2 = sp.sympify(lhs.replace("^", "**")), sp.sympify(rhs.replace("^", "**"))
            diff = sp.simplify(e1 - e2); eq, extra = (diff == 0), {}
            if not eq:
                if sp.simplify(e1 + e2) == 0: extra = {"sign_flip_detected": True, "detected_ratio": -1.0}
                elif e1 != 0 and (ratio := sp.simplify(e2 / e1)).is_number: extra = {"factor_conservation_error": True, "detected_ratio": float(ratio.evalf())}
            return {**check, "symbolic_status": "equivalent" if eq else "not_equivalent", "method": "sympy", "simplified_diff": str(diff), "free_symbols": sorted(str(s) for s in (e1.free_symbols | e2.free_symbols)), **extra}
        except Exception:
            pass
    try:
        return {**check, **_stdlib_compare_exprs(lhs, rhs)}
    except Exception as exc:
        return {**check, "symbolic_status": "parse_error", "reason": str(exc)}


def audit_derivation_steps(steps: list[dict[str, Any]], allow_sympy: bool = True) -> list[dict[str, Any]]:
    audited = []
    for st in steps:
        prev_e, next_e = str(st.get("prev_expr") or "").strip(), str(st.get("next_expr") or "").strip()
        if not prev_e or not next_e:
            audited.append({**st, "audit_status": "descriptive_only"}); continue
        scale = float(st.get("expected_scale", 1.0))
        chk = run_symbolic_check({"lhs_expr": prev_e if abs(scale - 1.0) < 1e-9 else f"({scale})*({prev_e})", "rhs_expr": next_e}, allow_sympy=allow_sympy)
        status = "conservation_verified" if chk.get("symbolic_status") == "equivalent" else ("sign_flip_detected" if chk.get("sign_flip_detected") else ("factor_conservation_error" if chk.get("factor_conservation_error") else "term_or_algebraic_error"))
        audited.append({**st, "audit_status": status, "symbolic_audit": chk})
    return audited


def check_boundary_limits(limit_checks: list[dict[str, Any]], allow_sympy: bool = True) -> list[dict[str, Any]]:
    results = []
    for lc in limit_checks:
        expr, var, target, expected = str(lc.get("python_expr") or "").strip(), str(lc.get("var") or "x").strip(), str(lc.get("target") or "0+").strip(), lc.get("expected")
        bindings = {k: float(v) for k, v in (lc.get("variable_bindings") or {}).items() if v is not None}
        if not expr:
            results.append({**lc, "limit_status": "insufficient_inputs"}); continue
        computed, method = None, "stdlib_asymptotic_probe"
        if sp is not None and allow_sympy:
            try:
                sym, se = sp.Symbol(var), sp.sympify(expr.replace("^", "**")).subs({sp.Symbol(k): v for k, v in bindings.items() if k != var})
                lv = sp.limit(se, sym, 0, "+") if target in ("0+", "0") else sp.limit(se, sym, 0, "-") if target == "0-" else sp.limit(se, sym, sp.oo) if target in ("inf", "+inf", "oo") else sp.limit(se, sym, -sp.oo) if target in ("-inf", "-oo") else sp.limit(se, sym, float(target))
                if not lv.has(sp.Limit):
                    method = "sympy"; computed = "inf" if lv == sp.oo else ("-inf" if lv == -sp.oo else (round(float(lv.evalf()), 8) if lv.is_number else None))
            except Exception:
                computed = None
        if computed is None:
            pts = [1e-3, 1e-6, 1e-9] if target in ("0+", "0") else [-1e-3, -1e-6, -1e-9] if target == "0-" else [1e3, 1e6, 1e9] if target in ("inf", "+inf", "oo") else [-1e3, -1e6, -1e9] if target in ("-inf", "-oo") else [float(target) + d for d in (1e-4, 1e-7, 1e-9)]
            vals = []
            for p in pts:
                try: vals.append(safe_eval_ast(expr, {**bindings, var: p}))
                except Exception: vals = []; break
            if len(vals) == 3:
                d1, d2 = vals[1] - vals[0], vals[2] - vals[1]
                if abs(vals[2]) > 1e6 and abs(vals[2]) > 10 * abs(vals[1]): computed = "inf" if vals[2] > 0 else "-inf"
                elif abs(d2) <= 1e-4 * max(1.0, abs(vals[2])) and (abs(d1) <= 1e-9 or abs(d2) < 0.25 * abs(d1)): computed = round(vals[2], 6)
                elif (d1 > 0.5 and (d2 >= 0.9 * d1 or abs(d2 - d1) <= 0.1 * max(1.0, abs(d1)))) or (d1 < -0.5 and (d2 <= 0.9 * d1 or abs(d2 - d1) <= 0.1 * max(1.0, abs(d1)))): computed = "inf" if d1 > 0 else "-inf"
                else: computed = "indeterminate"
            else:
                computed = "indeterminate"
        ok = isinstance(computed, (int, float)) if expected == "finite" else computed in ("inf", "-inf") if expected == "diverges" else (abs(float(computed) - float(expected)) <= float(lc.get("tol", 1e-3)) * max(1.0, abs(float(expected))) if isinstance(expected, (int, float)) and isinstance(computed, (int, float)) else str(computed) == str(expected))
        results.append({**lc, "computed_limit": computed, "method": method, "limit_status": "verified_limit" if ok else "limit_mismatch"})
    return results


def run_numerical_check(check: dict[str, Any]) -> dict[str, Any]:
    expr, bindings, reported = str(check.get("python_expr") or "").strip(), check.get("variable_bindings") or {}, check.get("reported_value")
    if not expr: return {**check, "verification_status": "insufficient_inputs", "reason": "No expression provided; refusing to fabricate missing formula."}
    if missing := [k for k, v in bindings.items() if v is None or v == "" or v == "unreported"]:
        return {**check, "verification_status": "insufficient_inputs", "reason": f"Missing operand(s) {missing}; never substituting 0."}
    out = {**check}
    if isinstance(var_units := check.get("variable_units"), dict) and var_units:
        ast_dim = infer_expr_dimension(expr, {str(k): str(v) for k, v in var_units.items()})
        out["ast_dimensional_check"] = ast_dim
        if ast_dim["status"] in ("dimensional_inhomogeneity", "parse_error"):
            out["verification_status"] = "dimensional_mismatch" if ast_dim["status"] == "dimensional_inhomogeneity" else "parse_error"; return out
        if check.get("lhs_unit") and ast_dim.get("dim_vec") is not None and (lhs_dv := parse_unit_dim(str(check["lhs_unit"]))) is not None and list(lhs_dv) != ast_dim["dim_vec"]:
            out["dimensional_check"] = {"status": "dimensional_mismatch", "lhs_si_vec": list(lhs_dv), "rhs_si_vec": ast_dim["dim_vec"]}
            out["verification_status"] = "dimensional_mismatch"; return out
    if check.get("lhs_unit") and check.get("rhs_unit"):
        out["dimensional_check"] = check_dimensional_consistency(str(check["lhs_unit"]), str(check["rhs_unit"]))
        if out["dimensional_check"]["status"] == "dimensional_mismatch":
            out["verification_status"] = "dimensional_mismatch"; return out
    try:
        numeric_env = {k: float(v) for k, v in bindings.items()}
        if any(not math.isfinite(val) for val in numeric_env.values()):
            return {**out, "verification_status": "non_finite_or_domain_error", "reason": "Non-finite operand supplied."}
        computed = safe_eval_ast(expr, numeric_env)
    except (ArithmeticError, TypeError) as exc: return {**out, "verification_status": "non_finite_or_domain_error", "reason": str(exc)}
    except ValueError as exc:
        return {**out, "verification_status": "non_finite_or_domain_error" if "domain" in str(exc).lower() else "insufficient_inputs", "reason": str(exc)}
    except Exception as exc: return {**out, "verification_status": "insufficient_inputs", "reason": f"Cannot evaluate expression safely: {exc}"}

    out["computed_value"] = computed
    if isinstance(reported, (int, float)) and math.isfinite(float(reported)):
        abs_err, rel_err = abs(computed - float(reported)), abs(computed - float(reported)) / max(abs(float(reported)), 1e-12)
        same_oom = (abs(computed) < 1e-12 and abs(float(reported)) < 1e-12) or (computed != 0 and reported != 0 and abs(math.log10(abs(computed)) - math.log10(abs(float(reported)))) < 0.5)
        matched = (abs_err <= float(check["abs_tol"])) if isinstance(check.get("abs_tol"), (int, float)) else (rel_err <= float(check.get("rel_tol", 0.02)))
        out.update({"abs_error": round(abs_err, 8), "rel_error": round(rel_err, 8), "order_of_magnitude_match": bool(same_oom), "tolerance_sensitivity": {f"rel_{t}": rel_err <= t for t in (0.005, 0.01, 0.02, 0.05)}, "verification_status": "verified_match" if matched else "mismatch_detected"})
    else:
        out["verification_status"] = "computed_no_reported_baseline"
    return out


def build_result(case_json_path: Path | None, extracted_json_path: Path, draft_path: Path | None, out_dir: Path) -> dict[str, Any]:
    raw_case, _ = load_json_safe(case_json_path)
    case_data = raw_case if isinstance(raw_case, dict) else {}
    extracted, ext_err = load_json_safe(extracted_json_path)
    if ext_err or not isinstance(extracted, dict):
        raise ValueError(f"Invalid extracted JSON ({extracted_json_path}): {ext_err}")

    missing_branch, paras, contract = bool(extracted.get("missing_math_branch", False)), extracted.get("paragraphs", []), case_data.get("output_contract", {})
    src, draft_err = load_json_safe(draft_path) if (draft_path and draft_path.exists()) else (extracted, None)
    if not isinstance(src, dict): src = extracted
    formulas, var_table = src.get("formulas", extracted.get("formulas", [])), list(src.get("variable_table", src.get("variable_definitions", [])))
    if not var_table and formulas:
        prose_by_sym, seen_syms = {b["symbol"]: b for b in extracted.get("prose_variable_bindings", []) if isinstance(b, dict)}, set()
        for f in formulas:
            for sym in f.get("normalized", {}).get("symbols") or []:
                if sym not in seen_syms:
                    seen_syms.add(sym); pb = prose_by_sym.get(sym)
                    var_table.append({"symbol": sym, "meaning": (pb.get("meaning") if pb else None) or (f"Value {pb['value']} {pb['unit']}" if pb and pb.get("value") is not None else "Unreported in extracted snippet; verify against full text."), "unit": pb["unit"] if pb else "unreported", "domain_or_range": "unreported", "definition_source": pb["definition_source"] if pb else "unreported", "locator": pb["locator"] if pb else f.get("locator", ""), "verbatim_excerpt": pb["verbatim_excerpt"] if pb else ""})

    derivations, sym_checks = audit_derivation_steps(src.get("derivation_steps", [])), [run_symbolic_check(sc) for sc in src.get("symbolic_checks", [])]
    numerical_checks, limit_checks = [run_numerical_check(c) for c in src.get("numerical_checks", [])], check_boundary_limits(src.get("limit_checks", []))
    uncertainties = list(src.get("uncertainties", [])) + [{"issue_type": "parse_warning", "description": w} for w in extracted.get("parse_warnings", [])]
    if draft_err: uncertainties.append({"issue_type": "draft_parse_error", "description": draft_err})
    if missing_branch:
        uncertainties.append({"issue_type": "missing_formula_or_raw_data", "description": "Snapshot lacks formula expressions or recalculable raw data; reported partial status without reverse-engineering formulas or zero-filling unknowns."})
        if not numerical_checks: numerical_checks.append({"check_id": "NC-MISSING-BRANCH", "formula_id": "none", "verification_status": "insufficient_inputs", "reason": "Missing formula expressions or raw data in snapshot."})

    num_bad, sym_bad, step_bad = {"mismatch_detected", "dimensional_mismatch", "insufficient_inputs", "non_finite_or_domain_error", "parse_error"}, {"not_equivalent", "parse_error"}, {"sign_flip_detected", "factor_conservation_error", "term_or_algebraic_error"}
    uncertainties += [{"issue_type": c["verification_status"], "description": f"Check {c.get('check_id', '')} flagged {c['verification_status']}."} for c in numerical_checks if c.get("verification_status") in num_bad]
    uncertainties += [{"issue_type": d["audit_status"], "description": f"Step {d.get('step_id', '')} flagged {d['audit_status']}."} for d in derivations if d.get("audit_status") in step_bad]
    uncertainties += [{"issue_type": "limit_mismatch", "description": f"Limit {lc.get('var')}->{lc.get('target')} got {lc.get('computed_limit')} vs {lc.get('expected')}."} for lc in limit_checks if lc.get("limit_status") == "limit_mismatch"]

    claims = [{"kind": "extracted_formula", "evidence": f["latex"], "source_id": f["source_id"], "location": f["locator"]} for f in formulas]
    evidence = [{"element_id": f["formula_id"], "source_id": f["source_id"], "locator": f["locator"], "verbatim_excerpt": f["latex"]} for f in formulas]
    if not claims and paras:
        claims.append({"kind": "cannot_determine", "evidence": paras[0]["text"][:220], "source_id": "input_text", "location": paras[0]["paragraph_id"]})
        evidence.append({"element_id": paras[0]["paragraph_id"], "source_id": "input_text", "locator": paras[0]["paragraph_id"], "verbatim_excerpt": paras[0]["text"][:220]})

    has_issues = any(c.get("verification_status") in num_bad for c in numerical_checks) or any(c.get("symbolic_status") in sym_bad for c in sym_checks) or any(d.get("audit_status") in step_bad for d in derivations) or any(lc.get("limit_status") == "limit_mismatch" for lc in limit_checks)
    use_ov = bool(draft_path and draft_path.exists() and not draft_err)
    status = (src.get("status") if use_ov else None) or ("partial" if (missing_branch or has_issues) else "success")
    reason = (src.get("status_reason") if use_ov else None) or ("Source snapshot lacks formula expressions or recalculable raw data; verified available metrics/context only." if missing_branch else ("Parsed formulas and detected dimensional, symbolic, sign/factor, boundary-limit, or numerical issues requiring review." if has_issues else f"Parsed {len(formulas)} formula(s), mapped {len(var_table)} variable(s), and verified {len(numerical_checks)} check(s)."))

    res: dict[str, Any] = {
        "case_id": str(case_data.get("case_id") or extracted.get("case_id") or ""), "status": status, "status_reason": reason,
        "result": {"missing_math_branch": missing_branch, "sympy_enabled": sp is not None, "formulas": formulas, "variable_table": var_table, "derivation_steps": derivations, "symbolic_checks": sym_checks, "numerical_checks": numerical_checks, "limit_checks": limit_checks, "reported_metrics_verified": src.get("reported_metrics_verified", extracted.get("reported_metrics_in_text", []))},
        "claims": claims, "evidence": evidence, "uncertainties": uncertainties,
    }
    res = apply_output_contract(res, contract, out_dir)
    write_json(out_dir / "result.json", res)
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify formula math with SymPy/AST/SI dimensions/limits and write result.json.")
    ap.add_argument("--case-json", type=Path, default=None); ap.add_argument("--extracted-json", type=Path, default=None)
    ap.add_argument("--draft", type=Path, default=None); ap.add_argument("--out-dir", type=Path, default=None); ap.add_argument("--md-out", type=Path, default=None)
    args = ap.parse_args()
    ext_p = discover_work_file(args.extracted_json, "formulas_extracted.json")
    if not ext_p: raise FileNotFoundError("Could not find formulas_extracted.json; run parse_mathml_and_tex.py first.")
    res = build_result(discover_case_json(args.case_json), ext_p, args.draft, discover_out_dir(args.out_dir))
    if args.md_out:
        b = res["result"]; args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(f"# Formula Verification (`{res['case_id']}`)\n- Status: `{res['status']}` — {res['status_reason']}\n- Formulas: {len(b['formulas'])} | Numerical: {len(b['numerical_checks'])} | Limits: {len(b['limit_checks'])} | Uncertainties: {len(res['uncertainties'])}\n", encoding="utf-8")
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "formulas": len(res["result"]["formulas"]), "sympy": res["result"]["sympy_enabled"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
