---
name: formula-parser-and-math-verifier
version: 3.1.0
description: >-
  MathML/LaTeX formula parser, SymPy + pure-stdlib symbolic & SI [M,L,T,I,Θ,N,J]
  dimensional verifier, boundary-limit checker, and step-by-step sign/factor
  auditor (challenge-7c37626c). Dotfile-safe auto-discovery, explicit vs
  unreported variable binding, tolerance sensitivity, and honest missing-branch
  handling without zero-filling unknowns.
---

# Formula Parser & Mathematical Reasoning Verifier (`challenge-7c37626c`)

Execute this **4-step deterministic workflow** under `/app/work` and deliver `/app/output/result.json` honoring `case_id` and `output_contract`.

**Core Integrity Rules:**
1. **Clean Output Contract**: Write `/app/output/result.json` (plus any explicit `output_contract` paths), preserving `case_id` verbatim. Keep drafts/MD reports in `/app/work/`, never `/app/output/`.
2. **Honest Status**: Emit `status="success"` only when formulas, SI dimensions, limits, and derivations verify cleanly. Emit `"partial"` when formulas, operands, or units are missing, dimensionally inconsistent, non-finite, or fail checks.
3. **Never Fabricate or Zero-Fill**: When `missing_math_branch: true`, verify explicit aggregate metrics only and report `"partial"`—never invent equations or substitute `0` for `null` operands.

## Step 1 — Dotfile-Safe Extraction & Normalization (`parse_mathml_and_tex.py`)

Auto-discovers `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping dotfiles (`.DS_Store`, `._*`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/parse_mathml_and_tex.py \
  --out /app/work/formulas_extracted.json \
  --md-out /app/work/formulas_extracted.md
```
Inspect `formulas[]` (`latex`, `brace_balanced`, `normalized.rhs_expr`, `normalized.syntax_valid`), `prose_variable_bindings[]`, `parse_warnings[]`, and `missing_math_branch`.

## Step 2 — Build Variable Table, Steps, Limits & Checks

Prepare `/app/work/math_draft.json` (or enrich extracted specs) with:
- `variable_table[]`: `symbol`, `meaning`, `unit`, `domain_or_range`, `locator`, `verbatim_excerpt`, `definition_source` (`"text_explicit"` | `"context_inferred"` | `"unreported"`).
- `derivation_steps[]`: `step_id`, `prev_expr`, `next_expr`, `expected_scale`, `assumptions_and_approximations[]`, `boundary_conditions`.
- `symbolic_checks[]`, `numerical_checks[]` (`variable_units` + `lhs_unit` for AST homogeneity; `null` for missing operands), and `limit_checks[]` (`var`, `target` `"0+"`/`"inf"`, `expected`).

## Step 3 — Verify Symbolic, SI Dimensions, Limits & Contract (`verify_formula_math.py`)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_formula_math.py \
  --extracted-json /app/work/formulas_extracted.json \
  --draft /app/work/math_draft.json \
  --out-dir /app/output \
  --md-out /app/work/verification_report.md
```
Verify `/app/output/result.json`:
- `symbolic_checks[]` (`equivalent` / `not_equivalent` via SymPy or stdlib probe).
- `ast_dimensional_check` & `dimensional_check` (`[M,L,T,I,Theta,N,J]` sum homogeneity & LHS/RHS match).
- `derivation_steps[]` (`conservation_verified`, `sign_flip_detected`, `factor_conservation_error`).
- `numerical_checks[]` (`verified_match`, `mismatch_detected`, `dimensional_mismatch`, `non_finite_or_domain_error`, `insufficient_inputs`) with `tolerance_sensitivity`.

## Step 4 — Zero-Deadlock Validation (`validate_math_output.py`)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_math_output.py \
  --extracted-json /app/work/formulas_extracted.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit `1`**: Missing/invalid `result.json`, empty deliverable, wrong `case_id`, missing required `output_contract` path, or `TODO`/`TBD`/placeholder text. Fix and re-run once.
- **Exit `0`**: Valid (`warnings[]` are advisory; patch real defects and finish).

## Edge-Case Guards & References
- **Corrupt / Missing Inputs**: Malformed XML/JSON and encrypted PDFs emit `parse_warnings[]` without crashing; missing `case.json` uses auto-discovery.
- **Pure-Stdlib Fallback**: Without `sympy`, deterministic multi-point AST probing, SI checking, and asymptotic limit sequences run automatically.
- References: [mathml-and-verification-rules.md](references/mathml-and-verification-rules.md), [math-output-schema.json](references/math-output-schema.json).
