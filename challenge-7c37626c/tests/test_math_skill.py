#!/usr/bin/env python3
"""Unit, SymPy symbolic/dimensional, negative, auto-discovery, and Harbor tests for challenge-7c37626c (V2)."""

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

from parse_mathml_and_tex import inspect_input_dir  # noqa: E402
from validate_math_output import validate  # noqa: E402
from verify_formula_math import build_result, check_dimensional_consistency, run_numerical_check, run_symbolic_check  # noqa: E402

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


class TestMathFormulaSkillV2(unittest.TestCase):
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
        self.assertTrue(100 <= len(lines) <= 200, msg=f"SKILL.md lines={len(lines)}")
        m = re.match(r"^---\n(.*?)\n---", skill_md, re.DOTALL)
        self.assertIsNotNone(m)
        for k in ("name:", "version:", "description:"):
            self.assertIn(k, m.group(1))
        self.assertIn("/app/output/result.json", skill_md)

        gh = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(gh, "https://github.com/liruirui321/bohr-academic-skills-2026-12/tree/main/challenge-7c37626c")

    def test_mathml_sympy_dimensional_and_numerical_checks(self) -> None:
        # SymPy symbolic equivalence
        sc = run_symbolic_check({"lhs_expr": "(a + b)^2", "rhs_expr": "a^2 + 2*a*b + b^2"})
        self.assertEqual(sc["symbolic_status"], "equivalent")

        # Dimensional check
        dc_ok = check_dimensional_consistency("W", "J/s")
        self.assertEqual(dc_ok["status"], "dimensionally_consistent")
        dc_bad = check_dimensional_consistency("J", "W")
        self.assertEqual(dc_bad["status"], "dimensional_mismatch")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_mathml_case(inp)

            extracted = inspect_input_dir(inp)
            self.assertFalse(extracted["missing_math_branch"])
            self.assertEqual(len(extracted["formulas"]), 1)
            self.assertIn(r"\frac", extracted["formulas"][0]["latex"])
            ext_path = work / "formulas_extracted.json"
            ext_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")

            draft = {
                "formulas": extracted["formulas"],
                "variable_table": [
                    {"symbol": "P_out", "meaning": "Output power", "unit": "W", "definition_source": "text_explicit", "locator": "p1", "verbatim_excerpt": "Output power P_out = 42.0 W"}
                ],
                "derivation_steps": [{"step_id": "S1", "transformation": "Direct substitution", "assumptions_and_approximations": ["Steady-state"], "boundary_conditions": "P_in > 0"}],
                "symbolic_checks": [{"lhs_expr": "(P_out/P_in)", "rhs_expr": "P_out/P_in"}],
                "numerical_checks": [
                    {"check_id": "NC-1", "formula_id": "eq-1", "python_expr": "P_out / P_in", "variable_bindings": {"P_out": 42.0, "P_in": 50.0}, "lhs_unit": "dimensionless", "rhs_unit": "W/W", "reported_value": 0.84}
                ],
            }
            draft_path = work / "math_draft.json"
            draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", ext_path, draft_path, out)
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
            # Aggregate metric only, NO formulas, NO case.json!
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

            # Fatal: placeholder -> exit 1
            (out / "result.json").write_text(json.dumps({"case_id": "", "result": {"note": "TODO"}}), encoding="utf-8")
            self.assertFalse(validate(None, None, out)["valid"])


if __name__ == "__main__":
    unittest.main()
