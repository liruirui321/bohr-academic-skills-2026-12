---
name: formula-parser-and-math-verifier
version: 3.0.0
description: >-
  MathML/LaTeX formula parser, SymPy + pure-stdlib symbolic & SI [M,L,T,I,Θ,N,J]
  dimensional verifier, boundary-limit checker, and step-by-step sign/factor
  auditor (challenge-7c37626c). Auto-discovers inputs, binds explicit vs
  unreported variables, writes /app/output/result.json cleanly, and handles
  missing-formula branches honestly without zero-filling unknowns.
---

# Formula Parser & Mathematical Reasoning Verifier (公式解析与数学推理)

Run this **4-step workflow** to parse formulas, map provenance-bound variables, execute symbolic + SI dimensional + boundary-limit + step-conservation checks, and write `/app/output/result.json`.

**Core Rules:**
1. **Clean Output Contract**: Always write `/app/output/result.json` (plus any explicit `output_contract` paths), preserving `case_id` verbatim. Keep intermediate JSON/MD drafts in `/app/work/`, never in `/app/output/`.
2. **Honest Status**: Emit `status="success"` when solvable formulas, units, limits, and derivations verify cleanly. Emit `"partial"` or `"cannot_determine"` ONLY when formulas, variables, or units are genuinely missing, dimensionally inconsistent, or fail checks.
3. **Never Fabricate or Zero-Fill**: If a snapshot lacks equations (`missing_math_branch: true`), verify explicit aggregate metrics only and report `"partial"`—never reverse-engineer missing formulas or substitute `0` for `null` operands.

## Step 1 — Extract MathML, LaTeX & Provenance

```bash
python3 -B /skills/weekly-skill/scripts/parse_mathml_and_tex.py \
  --out /app/work/formulas_extracted.json \
  --md-out /app/work/formulas_extracted.md
```
Inspect `/app/work/formulas_extracted.json`:
- Follow the actual paper's math in `task.md`, `formulas[]`, and `normalized` (`lhs_expr`, `rhs_expr`, `symbols`).
- Check `brace_balanced`, `locator`, and `missing_math_branch` (prose metrics stay in `reported_metrics_in_text`).

## Step 2 — Build Variable Table, Steps, Limits & Checks

Prepare `/app/work/math_draft.json` (or enrich extracted specs) with:
- `variable_table[]`: `symbol`, `meaning`, `unit`, `domain_or_range`, `locator`, `verbatim_excerpt`, `definition_source` (`"text_explicit"` | `"context_inferred"` | `"unreported"`).
- `derivation_steps[]`: `step_id`, `prev_expr`, `next_expr`, `expected_scale`, `assumptions_and_approximations[]`, `boundary_conditions`.
- `symbolic_checks[]`, `numerical_checks[]` (include `variable_units` + `lhs_unit` for AST sum-homogeneity checks; use `null` for missing operands), and `limit_checks[]` (`var`, `target` `"0+"`/`"inf"`, `expected`).

## Step 3 — Verify Symbolic, SI Dimensions, Limits & Write `/app/output/result.json`

```bash
python3 -B /skills/weekly-skill/scripts/verify_formula_math.py \
  --extracted-json /app/work/formulas_extracted.json \
  --draft /app/work/math_draft.json \
  --out-dir /app/output
```
Confirm `/app/output/result.json`:
- `symbolic_checks[]` (`equivalent` / `not_equivalent` via SymPy or pure-stdlib probe).
- `ast_dimensional_check` & `dimensional_check` (`[M,L,T,I,Theta,N,J]` sum homogeneity & LHS/RHS match).
- `derivation_steps[]` (`conservation_verified`, `sign_flip_detected`, `factor_conservation_error`).
- `limit_checks[]` (`verified_limit` / `limit_mismatch`) and `numerical_checks[]` (`insufficient_inputs` on `null`).

## Step 4 — Zero-Deadlock Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_math_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- `exit 1`: Missing/invalid `result.json`, empty deliverable, wrong `case_id`, or `TODO`/`TBD`/placeholder text. Fix and re-run once.
- `exit 0` with `warnings`: Advisory checks (missing-branch status, brace balance, excerpts, null bindings); patch real defects and finish.

## Edge-Case Playbook
- **No `case.json` Mode**: Scripts auto-discover `artifacts/*.xml`, PDFs, JSON, and `.md`/`.txt` in `/input`, `/app/input`, `./input`, or `cwd`.
- **Pure-Stdlib Fallback**: If `sympy` is unavailable, `verify_formula_math.py` runs deterministic multi-point AST probing, SI `[M,L,T,I,Theta,N,J]` checking, and asymptotic limit sequences automatically.

See [mathml-and-verification-rules.md](references/mathml-and-verification-rules.md) and [math-output-schema.json](references/math-output-schema.json).
