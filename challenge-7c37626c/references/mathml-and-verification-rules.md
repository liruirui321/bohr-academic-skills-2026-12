# MathML, SymPy Symbolic/Dimensional & Verification Rules (V2)

## 1. Deliverable Target (`/app/output/result.json`)
- Always write `/app/output/result.json` honoring `case.json`'s `output_contract` (`case_id`, `status`, `result`, `claims`, `evidence`, `uncertainties`).

## 2. MathML-to-LaTeX & Metric Separation (`parse_mathml_and_tex.py`)
- Preserves `<mfrac>`, `<msup>`, `<msub>`, `<msubsup>`, `<mmultiscripts>`, `<msqrt>`, `<mroot>`, `<mover>`, `<munder>`, `<munderover>`, `<mfenced>`, `<menclose>`, and `<mtable>`.
- Separates prose aggregate metrics (`n = 12`, `p = 0.05`, `accuracy = 88.5%`) into `reported_metrics_in_text` so missing-formula snapshots (`missing_math_branch: true`) are detected accurately without brittle regex false positives.

## 3. SymPy, Dimensional & Safe AST Verification (`verify_formula_math.py`)
- **Symbolic Equivalence**: `sympy.simplify(lhs - rhs) == 0` checks algebraic rearrangements and reports `free_symbols`.
- **Dimensional Consistency**: Compares 7-base SI dimension vectors across `lhs_unit` and `rhs_unit` (e.g., `W` vs `J/s` -> `dimensionally_consistent`; `J` vs `W` -> `dimensional_mismatch`).
- **Safe Numerical Substitution**: Evaluates via SymPy / Python `ast.parse` allowlist only. Missing operands (`null`/`""`/`"unreported"`) yield `verification_status: "insufficient_inputs"`—never substitute `0`.

## 4. Zero-Deadlock Validation (`validate_math_output.py`)
- **Exit 1 ONLY on**: missing/invalid `/app/output/result.json`, empty deliverable (or missing required `output_contract` path), `case_id` mismatch when `case.json` specifies one, or unreplaced placeholder strings.
- **Exit 0 with `warnings`**: advisory checks for `missing_math_branch`, brace balance, provenance excerpts, and null-binding checks.
