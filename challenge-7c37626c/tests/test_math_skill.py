#!/usr/bin/env python3
"""Unit, LaTeX normalization, SI [M,L,T,I,Theta,N,J] dimensional, limit, sign/factor audit, and Harbor tests for challenge-7c37626c."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from parse_mathml_and_tex import inspect_input_dir, normalize_latex_to_expr  # noqa: E402
from validate_math_output import validate  # noqa: E402
from verify_formula_math import (  # noqa: E402
    audit_derivation_steps,
    build_result,
    check_boundary_limits,
    check_dimensional_consistency,
    infer_expr_dimension,
    run_numerical_check,
    run_symbolic_check,
)

PARSER = SCRIPTS_DIR / "parse_mathml_and_tex.py"
VERIFIER = SCRIPTS_DIR / "verify_formula_math.py"
VALIDATOR = SCRIPTS_DIR / "validate_math_output.py"


def write_mathml_case(inp: Path) -> None:
    (inp / "case.json").write_text(
        json.dumps({"case_id": "TEST-MATH-01", "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}}}),
        encoding="utf-8",
    )
    (inp / "task.md").write_text("Parse MathML formula, map variables, and verify P_out / P_in = 0.84.", encoding="utf-8")
    (inp / "artifacts").mkdir(parents=True, exist_ok=True)
    (inp / "artifacts" / "source-formulas.xml").write_text(
        '<root xmlns:mml="http://www.w3.org/1998/Math/MathML">'
        '<disp-formula id="eq-1"><mml:math>'
        '<mml:mi>η</mml:mi><mml:mo>=</mml:mo>'
        '<mml:mfrac><mml:msub><mml:mi>P</mml:mi><mml:mi>out</mml:mi></mml:msub>'
        '<mml:msub><mml:mi>P</mml:mi><mml:mi>in</mml:mi></mml:msub></mml:mfrac>'
        '</mml:math></disp-formula></root>',
        encoding="utf-8",
    )
    (inp / "artifacts" / "publisher-source.xml").write_text(
        "<article><body><p id='p1'>Output power P_out = 42.0 W for input power P_in = 50.0 W gives eta = 0.84.</p></body></article>",
        encoding="utf-8",
    )


class TestMathFormulaSkillV3(unittest.TestCase):
    def test_harbor_package_compliance(self) -> None:
        files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
        self.assertTrue(1 <= len(files) <= 50)
        total_bytes = 0
        for f in files:
            self.assertFalse(f.is_symlink())
            rel = f.relative_to(SKILL_DIR).as_posix()
            self.assertNotIn("__pycache__", rel)
            self.assertFalse(rel.endswith((".pyc", ".log", ".pdf", ".docx")))
            sz = f.stat().st_size
            self.assertLessEqual(sz, 500 * 1024)
            total_bytes += sz
            f.read_text(encoding="utf-8")
        self.assertLessEqual(total_bytes, 2 * 1024 * 1024)

        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        lines = skill_md.splitlines()
        self.assertTrue(65 <= len(lines) <= 82, msg=f"SKILL.md lines={len(lines)}")
        self.assertLessEqual(len(skill_md.encode("utf-8")), 5800)
        m = re.match(r"^---\n(.*?)\n---", skill_md, re.DOTALL)
        self.assertIsNotNone(m)
        for k in ("name:", "version:", "description:"):
            self.assertIn(k, m.group(1))
        self.assertIn("/app/output/result.json", skill_md)

        gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(gh, "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-7c37626c")

    def test_latex_norm_si_dimensions_limits_and_stdlib_fallback(self) -> None:
        norm = normalize_latex_to_expr(r"E = \frac{1}{2} m v^{2} + m g h")
        self.assertEqual(norm["lhs_expr"], "E")
        self.assertEqual(set(norm["symbols"]), {"E", "g", "h", "m", "v"})

        # SI dimensions including parenthesized units and inhomogeneous sums
        self.assertEqual(check_dimensional_consistency("W", "J/s")["status"], "dimensionally_consistent")
        self.assertEqual(check_dimensional_consistency("J/(mol*K)", "kg*m^2/(s^2*mol*K)")["status"], "dimensionally_consistent")
        self.assertEqual(check_dimensional_consistency("J", "W")["status"], "dimensional_mismatch")

        inhom = infer_expr_dimension("v*t + a*t", {"v": "m/s", "t": "s", "a": "m/s^2"})
        self.assertEqual(inhom["status"], "dimensional_inhomogeneity")
        self.assertTrue(any("dimensional_inhomogeneity_in_sum" in e for e in inhom["errors"]))

        bad_exp = infer_expr_dimension("exp(t)", {"t": "s"})
        self.assertEqual(bad_exp["status"], "dimensional_inhomogeneity")

        # SymPy + Pure-Stdlib symbolic fallback
        for allow_sympy in (True, False):
            sc = run_symbolic_check({"lhs_expr": "(a + b)^2", "rhs_expr": "a^2 + 2*a*b + b^2"}, allow_sympy=allow_sympy)
            self.assertEqual(sc["symbolic_status"], "equivalent")

            steps = audit_derivation_steps([
                {"step_id": "S_OK", "prev_expr": "0.5 * m * v^2", "next_expr": "(m * v^2) / 2"},
                {"step_id": "S_SIGN", "prev_expr": "-k * x", "next_expr": "k * x"},
                {"step_id": "S_FAC2", "prev_expr": "0.5 * k * x^2", "next_expr": "k * x^2"},
            ], allow_sympy=allow_sympy)
            self.assertEqual(steps[0]["audit_status"], "conservation_verified")
            self.assertEqual(steps[1]["audit_status"], "sign_flip_detected")
            self.assertEqual(steps[2]["audit_status"], "factor_conservation_error")

            lims = check_boundary_limits([
                {"var": "x", "target": "0+", "python_expr": "x / (1 + x)", "expected": 0.0},
                {"var": "x", "target": "inf", "python_expr": "x / (1 + x)", "expected": 1.0},
                {"var": "x", "target": "0+", "python_expr": "log(x)", "expected": "-inf"},
                {"var": "x", "target": "inf", "python_expr": "ln(x)", "expected": "inf"},
            ], allow_sympy=allow_sympy)
            self.assertEqual(lims[0]["limit_status"], "verified_limit")
            self.assertEqual(lims[1]["limit_status"], "verified_limit")
            self.assertEqual(lims[2]["limit_status"], "verified_limit")
            self.assertEqual(lims[3]["limit_status"], "verified_limit")

        # Negative exponent AST dimension inference & ln() alias
        neg_dim = infer_expr_dimension("h * c * lam**(-1)", {"h": "J*s", "c": "m/s", "lam": "m"})
        self.assertEqual(neg_dim["status"], "dimensionally_consistent")
        self.assertEqual(neg_dim["dim_vec"], [1, 2, -2, 0, 0, 0, 0])
        neg_inhom = infer_expr_dimension("k_B * T + h * c * lam", {"k_B": "J/K", "T": "K", "h": "J*s", "c": "m/s", "lam": "m"})
        self.assertEqual(neg_inhom["status"], "dimensional_inhomogeneity")
        nc_ln = run_numerical_check({"check_id": "NC-LN", "formula_id": "eq-ln", "python_expr": "ln(x)", "variable_bindings": {"x": 2.0}, "reported_value": 0.693147})
        self.assertEqual(nc_ln["verification_status"], "verified_match")

    def test_mathml_end_to_end_clean_success(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_mathml_case(inp)

            extracted = inspect_input_dir(inp)
            self.assertFalse(extracted["missing_math_branch"])
            self.assertEqual(extracted["status"], "success")
            self.assertEqual(len(extracted["formulas"]), 1)
            self.assertIn(r"\frac", extracted["formulas"][0]["latex"])
            ext_path = work / "formulas_extracted.json"
            ext_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")

            draft = {
                "formulas": extracted["formulas"],
                "variable_table": [
                    {"symbol": "P_out", "meaning": "Output power", "unit": "W", "definition_source": "text_explicit", "locator": "p1", "verbatim_excerpt": "Output power P_out = 42.0 W"}
                ],
                "derivation_steps": [{"step_id": "S1", "prev_expr": "P_out / P_in", "next_expr": "P_out / P_in", "transformation": "Direct substitution", "assumptions_and_approximations": ["Steady-state"], "boundary_conditions": "P_in > 0"}],
                "symbolic_checks": [{"lhs_expr": "(P_out/P_in)", "rhs_expr": "P_out/P_in"}],
                "numerical_checks": [
                    {"check_id": "NC-1", "formula_id": "eq-1", "python_expr": "P_out / P_in", "variable_bindings": {"P_out": 42.0, "P_in": 50.0}, "variable_units": {"P_out": "W", "P_in": "W"}, "lhs_unit": "dimensionless", "rhs_unit": "W/W", "reported_value": 0.84}
                ],
            }
            draft_path = work / "math_draft.json"
            draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", ext_path, draft_path, out)
            self.assertEqual(res["status"], "success")
            self.assertEqual(res["result"]["numerical_checks"][0]["verification_status"], "verified_match")
            self.assertTrue((out / "result.json").exists())

            rep = validate(inp / "case.json", ext_path, out)
            self.assertTrue(rep["valid"], msg=rep["errors"])

    def test_missing_branch_auto_discovery_and_zero_deadlock(self) -> None:
        nc = run_numerical_check({"check_id": "NC-MISS", "formula_id": "eq-1", "python_expr": "a / b", "variable_bindings": {"a": 10.0, "b": None}})
        self.assertEqual(nc["verification_status"], "insufficient_inputs")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            out.mkdir()
            (inp / "notes.md").write_text("Aggregate metrics: n = 24, accuracy = 88.5%, p = 0.03.", encoding="utf-8")
            p1 = subprocess.run([sys.executable, "-B", str(PARSER)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p1.returncode, 0, msg=p1.stderr)
            ext = json.loads((work / "formulas_extracted.json").read_text(encoding="utf-8"))
            self.assertTrue(ext["missing_math_branch"])
            self.assertGreaterEqual(len(ext["reported_metrics_in_text"]), 2)

            p2 = subprocess.run([sys.executable, "-B", str(VERIFIER)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p2.returncode, 0, msg=p2.stderr)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "partial")

            p3 = subprocess.run([sys.executable, "-B", str(VALIDATOR)], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p3.returncode, 0, msg=p3.stdout + p3.stderr)

            (out / "result.json").write_text(json.dumps({"case_id": "", "result": {"note": "TODO"}}), encoding="utf-8")
            self.assertFalse(validate(None, None, out)["valid"])

    def test_adversarial_dotfiles_corrupt_xml_scinot_and_nan(self) -> None:
        # Scientific notation 1e-5 must NOT become 1*e-5
        norm_sci = normalize_latex_to_expr(r"y = 1e-5 \cdot x + \hat{b}")
        self.assertIn("1e-5*x", norm_sci["rhs_expr"])
        self.assertTrue(norm_sci["syntax_valid"])

        # Division by zero / NaN operand must be flagged non_finite_or_domain_error, never verified_match
        div0 = run_numerical_check({"check_id": "NC-DIV0", "formula_id": "eq-1", "python_expr": "a / b", "variable_bindings": {"a": 5.0, "b": 0.0}, "reported_value": 0.0})
        self.assertEqual(div0["verification_status"], "non_finite_or_domain_error")
        nan_op = run_numerical_check({"check_id": "NC-NAN", "formula_id": "eq-1", "python_expr": "a * b", "variable_bindings": {"a": float("nan"), "b": 2.0}, "reported_value": 0.0})
        self.assertEqual(nan_op["verification_status"], "non_finite_or_domain_error")

        # Dotfile-only ./input must fall back to ./materials, and corrupt XML/JSON must not crash
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "input").mkdir()
            (root / "input" / ".DS_Store").write_text("junk", encoding="utf-8")
            mat = root / "materials"
            mat.mkdir()
            (mat / ".hidden.xml").write_text("<math><mi>z</mi></math>", encoding="utf-8")
            (mat / "bad.xml").write_text("<root><unclosed>", encoding="utf-8")
            (mat / "bad.json").write_text("{not_valid_json", encoding="utf-8")
            (mat / "paper.md").write_text("Energy relation $E = m * c^2$ where m denotes rest mass. Tolerance eps = 1e-5 in steady flow.\n", encoding="utf-8")
            p1 = subprocess.run([sys.executable, "-B", str(PARSER), "--out", str(root / "work" / "ext.json")], cwd=str(root), capture_output=True, text=True, check=False)
            self.assertEqual(p1.returncode, 0, msg=p1.stderr)
            ext = json.loads((root / "work" / "ext.json").read_text(encoding="utf-8"))
            self.assertEqual(len(ext["formulas"]), 1)
            self.assertEqual(ext["formulas"][0]["kind"], "inline_tex")
            self.assertGreaterEqual(len(ext["parse_warnings"]), 2)
            self.assertTrue(any(b["symbol"] == "m" for b in ext["prose_variable_bindings"]))
            eps_b = next(b for b in ext["prose_variable_bindings"] if b["symbol"] == "eps")
            self.assertAlmostEqual(eps_b["value"], 1e-5)
            self.assertEqual(eps_b["unit"], "unreported")

            # Math domain errors (negative sqrt, non-positive log, (-1)**0.5) must be non_finite_or_domain_error
            self.assertEqual(run_numerical_check({"check_id": "NC-SQRT", "formula_id": "f", "python_expr": "sqrt(x)", "variable_bindings": {"x": -1.0}})["verification_status"], "non_finite_or_domain_error")
            self.assertEqual(run_numerical_check({"check_id": "NC-LOG", "formula_id": "f", "python_expr": "log(x)", "variable_bindings": {"x": 0.0}})["verification_status"], "non_finite_or_domain_error")
            self.assertEqual(run_numerical_check({"check_id": "NC-CPX", "formula_id": "f", "python_expr": "x**0.5", "variable_bindings": {"x": -4.0}})["verification_status"], "non_finite_or_domain_error")

            # Validator must reject dishonest status='success' when failing checks exist
            out_dir = root / "output"
            out_dir.mkdir(exist_ok=True)
            (out_dir / "result.json").write_text(json.dumps({
                "case_id": "DISHONEST",
                "status": "success",
                "result": {"numerical_checks": [{"check_id": "NC-BAD", "verification_status": "non_finite_or_domain_error"}]},
            }), encoding="utf-8")
            vrep = validate(None, None, out_dir)
            self.assertFalse(vrep["valid"])
            self.assertTrue(any("Dishonest status" in e for e in vrep["errors"]))


if __name__ == "__main__":
    unittest.main()
