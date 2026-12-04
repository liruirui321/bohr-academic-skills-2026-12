#!/usr/bin/env python3
"""Unit and negative tests for challenge-7c37626c (Math Formula skill)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from parse_mathml_and_tex import inspect_input_dir  # noqa: E402
from validate_math_output import validate  # noqa: E402
from verify_formula_math import build_result, run_numerical_check  # noqa: E402


def write_mathml_case(inp: Path) -> None:
    (inp / "case.json").write_text(
        json.dumps(
            {
                "case_id": "TEST-MATH-01",
                "output_contract": {"result_json": {"type": "path", "required": True, "value": "result.json"}},
            }
        ),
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


class TestMathFormulaSkill(unittest.TestCase):
    def test_mathml_extraction_and_ast_verification(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            write_mathml_case(inp)

            extracted = inspect_input_dir(inp)
            self.assertFalse(extracted["missing_math_branch"])
            self.assertEqual(len(extracted["formulas"]), 1)
            latex = extracted["formulas"][0]["latex"]
            self.assertIn(r"\frac", latex)
            self.assertIn(r"\eta", latex)
            self.assertTrue(extracted["formulas"][0]["brace_balanced"])

            ext_path = work / "formulas_extracted.json"
            ext_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")

            draft = {
                "formulas": extracted["formulas"],
                "variable_table": [
                    {
                        "symbol": "P_out",
                        "meaning": "Output power",
                        "unit": "W",
                        "definition_source": "text_explicit",
                        "locator": "p1",
                        "verbatim_excerpt": "Output power P_out = 42.0 W",
                    }
                ],
                "derivation_steps": [
                    {
                        "step_id": "S1",
                        "transformation": "Direct substitution",
                        "assumptions_and_approximations": ["Steady-state"],
                        "boundary_conditions": "P_in > 0",
                    }
                ],
                "numerical_checks": [
                    {
                        "check_id": "NC-1",
                        "formula_id": "eq-1",
                        "python_expr": "P_out / P_in",
                        "variable_bindings": {"P_out": 42.0, "P_in": 50.0},
                        "reported_value": 0.84,
                    }
                ],
            }
            draft_path = work / "math_draft.json"
            draft_path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", ext_path, draft_path, out)
            self.assertEqual(res["result"]["numerical_checks"][0]["verification_status"], "verified_match")

            report = validate(inp / "case.json", ext_path, out)
            self.assertTrue(report["valid"], msg=f"Unexpected errors: {report['errors']}")

    def test_missing_branch_and_negative_zero_fill_rejection(self) -> None:
        # 1. Missing operand refuses 0-fill
        nc = run_numerical_check(
            {"check_id": "NC-MISS", "formula_id": "eq-1", "python_expr": "a / b", "variable_bindings": {"a": 10.0, "b": None}}
        )
        self.assertEqual(nc["verification_status"], "insufficient_inputs")

        # 2. Missing math branch in input must NOT produce status='success'
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "input", root / "work", root / "output"
            inp.mkdir()
            work.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "TEST-MISS-02"}), encoding="utf-8")
            (inp / "notes.md").write_text("Aggregate accuracy was 88.5% on test split; no formulas provided.", encoding="utf-8")

            extracted = inspect_input_dir(inp)
            self.assertTrue(extracted["missing_math_branch"])
            ext_path = work / "formulas_extracted.json"
            ext_path.write_text(json.dumps(extracted, ensure_ascii=False), encoding="utf-8")

            res = build_result(inp / "case.json", ext_path, None, out)
            self.assertEqual(res["status"], "partial")
            self.assertTrue(validate(inp / "case.json", ext_path, out)["valid"])

            # Negative check: force status='success' on missing_math_branch -> validator MUST fail
            res["status"] = "success"
            (out / "result.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
            bad_report = validate(inp / "case.json", ext_path, out)
            self.assertFalse(bad_report["valid"])
            self.assertIn("missing_math_branch=true", "\n".join(bad_report["errors"]))


if __name__ == "__main__":
    unittest.main()
