#!/usr/bin/env python3
"""
Safe AST-based numerical substitution, symbol-coverage, and missing-branch builder
for challenge-7c37626c (Formula Parsing & Mathematical Reasoning).
Never uses eval(); never substitutes 0 for missing variables.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import operator
import re
from pathlib import Path
from typing import Any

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


def safe_eval_ast(expr: str, env: dict[str, float]) -> float:
    """Evaluate a pure mathematical expression safely via Python AST."""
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
            args = [_eval(a) for a in node.args]
            return float(SAFE_FUNCS[node.func.id](*args))
        raise ValueError(f"Unsupported AST node: {type(node).__name__}")

    return _eval(tree)


def run_numerical_check(check: dict[str, Any]) -> dict[str, Any]:
    expr = str(check.get("python_expr") or "").strip()
    bindings = check.get("variable_bindings") or {}
    reported = check.get("reported_value")

    if not expr:
        return {
            **check,
            "verification_status": "insufficient_inputs",
            "reason": "No executable expression provided; refusing to reverse-engineer missing formula.",
        }

    # Check for null/missing operands without ever substituting 0
    missing_vars = [k for k, v in bindings.items() if v is None or v == "" or v == "unreported"]
    if missing_vars:
        return {
            **check,
            "verification_status": "insufficient_inputs",
            "reason": f"Missing operand value(s) {missing_vars}; cannot substitute 0 for unknown inputs.",
        }

    try:
        numeric_env = {k: float(v) for k, v in bindings.items()}
        computed = safe_eval_ast(expr, numeric_env)
    except Exception as exc:
        return {
            **check,
            "verification_status": "insufficient_inputs",
            "reason": f"Cannot evaluate expression cleanly: {exc}",
        }

    out = {**check, "computed_value": computed}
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


def build_result(case_json_path: Path, extracted_json_path: Path, draft_path: Path | None, out_dir: Path) -> dict[str, Any]:
    case_data = json.loads(case_json_path.read_text(encoding="utf-8")) if case_json_path.exists() else {}
    extracted = json.loads(extracted_json_path.read_text(encoding="utf-8"))
    missing_branch = bool(extracted.get("missing_math_branch", False))
    paras = extracted.get("paragraphs", [])

    if draft_path and draft_path.exists():
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
        formulas = draft.get("formulas", extracted.get("formulas", []))
        var_table = draft.get("variable_table", [])
        derivations = draft.get("derivation_steps", [])
        raw_checks = draft.get("numerical_checks", [])
        reported_metrics = draft.get("reported_metrics_verified", [])
        uncertainties = draft.get("uncertainties", [])
        status_override = draft.get("status")
        status_reason_override = draft.get("status_reason")
    else:
        formulas = extracted.get("formulas", [])
        var_table = []
        for f in formulas:
            # Extract ASCII/Greek single-letter candidate symbols not part of \commands
            cleaned = re.sub(r"\\[a-zA-Z]+", " ", f.get("latex", ""))
            for sym in sorted(set(re.findall(r"\b[A-Za-z]\b", cleaned))):
                if not any(v["symbol"] == sym for v in var_table):
                    var_table.append(
                        {
                            "symbol": sym,
                            "meaning": "Unreported in extracted snippet; verify against full text.",
                            "unit": "unreported",
                            "domain_or_range": "unreported",
                            "definition_source": "unreported",
                            "locator": f.get("locator", ""),
                            "verbatim_excerpt": "",
                        }
                    )
        derivations = []
        raw_checks = []
        reported_metrics = []
        uncertainties = []
        status_override = None
        status_reason_override = None

    numerical_checks = [run_numerical_check(c) for c in raw_checks]
    if missing_branch:
        uncertainties.append(
            {
                "issue_type": "missing_formula_or_raw_data",
                "description": "Snapshot lacks formula expressions or recalculable per-item data; reported partial status without reverse-engineering formulas or zero-filling unknowns.",
            }
        )
        if not numerical_checks:
            numerical_checks.append(
                {
                    "check_id": "NC-MISSING-BRANCH",
                    "formula_id": "none",
                    "verification_status": "insufficient_inputs",
                    "reason": "Missing formula expressions or raw data in snapshot.",
                }
            )

    evidence: list[dict[str, Any]] = []
    for f in formulas:
        evidence.append(
            {
                "element_id": f["formula_id"],
                "source_id": f["source_id"],
                "locator": f["locator"],
                "verbatim_excerpt": f["latex"],
            }
        )
    if not evidence and paras:
        evidence.append(
            {
                "element_id": paras[0]["paragraph_id"],
                "source_id": "input_text",
                "locator": paras[0]["paragraph_id"],
                "verbatim_excerpt": paras[0]["text"][:220],
            }
        )

    if missing_branch:
        status = status_override or "partial"
        status_reason = status_reason_override or "Source snapshot lacks formula expressions or recalculable raw data; verified available text context only."
    elif any(c.get("verification_status") == "mismatch_detected" for c in numerical_checks):
        status = status_override or "partial"
        status_reason = status_reason_override or "Parsed formulas and detected numerical mismatch requiring review."
    else:
        status = status_override or "success"
        status_reason = status_reason_override or f"Parsed {len(formulas)} formula(s), mapped {len(var_table)} variable(s), and executed {len(numerical_checks)} check(s)."

    res = {
        "case_id": case_data.get("case_id", extracted.get("case_id", "")),
        "status": status,
        "status_reason": status_reason,
        "result": {
            "missing_math_branch": missing_branch,
            "formulas": formulas,
            "variable_table": var_table,
            "derivation_steps": derivations,
            "numerical_checks": numerical_checks,
            "reported_metrics_verified": reported_metrics,
        },
        "evidence": evidence,
        "uncertainties": uncertainties,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify formula math and build result.json.")
    parser.add_argument("--case-json", type=Path, required=True)
    parser.add_argument("--extracted-json", type=Path, required=True)
    parser.add_argument("--draft", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    res = build_result(args.case_json, args.extracted_json, args.draft, args.out_dir)
    print(json.dumps({"case_id": res["case_id"], "status": res["status"], "formulas": len(res["result"]["formulas"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
