---
name: formula-parser-and-math-verifier
version: 2.0.0
description: >-
  MathML/LaTeX formula parser, SymPy symbolic & SI dimensional verifier,
  provenance-bound variable mapper, and safe AST numerical calculator
  (challenge-7c37626c). Auto-discovers XML/JSON/PDF/MD inputs, extracts MathML
  equations cleanly, separates text-explicit vs inferred variable definitions,
  writes /app/output/result.json matching live output_contract, and handles
  missing-formula branches honestly without zero-filling unknowns.
---

# Formula Parser & Mathematical Reasoning Verifier (V2 / 公式解析与数学推理)

Use this **4-step workflow** to parse mathematical formulas, map provenance-bound variables, run `SymPy` + safe AST + dimensional checks, and deliver **`/app/output/result.json`** matching the case's live `output_contract`.

**Core Rules / 核心红线:**
1. **Final Deliverable Path**: Always write **`/app/output/result.json`** (and any required `output_contract` paths), preserving `case_id` verbatim when `case.json` is present.
2. **Honor Live `output_contract`**: Check `case.json`'s `output_contract` first. Emit `status` (`"answered"` | `"partial"` | `"insufficient_evidence"` | `"input_error"`), `result`, `claims` (`kind`, `evidence`, `source_id`, `location`), `evidence`, and `uncertainties`.
3. **Never Fabricate Missing Formulas or Zero-Fill / 严禁反推或填零**: When a snapshot lacks formula expressions or recalculable raw data (`missing_math_branch: true`), verify any reported aggregate metrics/conditions that ARE present and report `"partial"` or `"insufficient_evidence"`—never reverse-engineer missing formulas or substitute `0` for unknown operands.

---

## Step 1 — Auto-Discover Inputs & Extract MathML / LaTeX Formulas (公式与上下文抽取)

Run the multi-format extractor (auto-discovers `/input`, `/app/input`, `./input`, or `cwd`; works with or without `case.json`; supports `artifacts/source-formulas.xml`, `publisher-source.xml`, PDF, JSON, and Markdown):

```bash
python3 -B /skills/weekly-skill/scripts/parse_mathml_and_tex.py \
  --out /app/work/formulas_extracted.json \
  --md-out /app/work/formulas_extracted.md
```
Inspect `/app/work/formulas_extracted.json`:
- Follow the **actual paper's mathematical objects** in `task.md` and `formulas[]` (never assume formulas from stale domain tags).
- Verify `brace_balanced` and provenance (`formula_id`, `source_id`, `locator`) for every MathML (`mfrac`, `msup`, `msub`, `msubsup`, `msqrt`, `mtable`) and TeX equation.
- Check `missing_math_branch`: prose metric summaries (`n = 12`, `p = 0.05`, `accuracy = 88.5%`) are separated into `reported_metrics_in_text` rather than falsely treated as symbolic equations.

---

## Step 2 — Build Variable Table & Derivation Draft (变量溯源与推导拆解)

Create `/app/work/math_draft.json` combining extracted `formulas[]` with:
1. **`variable_table[]`**: For every symbol in each formula, record `symbol`, `latex`, `meaning`, `unit` (or `"dimensionless"` / `"unreported"`), `domain_or_range`, `locator`, `verbatim_excerpt`, and `definition_source`:
   - `"text_explicit"`: directly defined in the source text (attach verbatim excerpt).
   - `"context_inferred"`: unambiguously inferred from equation context (state basis).
   - `"unreported"`: undefined in supplied materials (do not guess textbook definitions as author claims).
2. **`derivation_steps[]`**: Decompose derivations into checkable steps (`step_id`, `from_formula_id`, `to_formula_id`, `transformation`, `assumptions_and_approximations[]`, `boundary_conditions`, `cross_formula_dependencies[]`).
3. **`symbolic_checks[]` & `numerical_checks[]`**: Prepare algebraic equivalences (`lhs_expr`, `rhs_expr`) and numerical checks (`python_expr`, `variable_bindings`, `lhs_unit`, `rhs_unit`, `reported_value`). Set missing operands to `null`—never `0`.

---

## Step 3 — Run SymPy + Dimensional + Safe AST Calculator & Write `/app/output/result.json` (符号与数值核验并交付)

Run the verifier to execute SymPy symbolic equivalence (`simplify(lhs - rhs) == 0`), SI dimensional consistency (`W` vs `J/s`, `Pa` vs `N/m^2`), and safe AST substitution (no `eval()`), and **write `/app/output/result.json`**:

```bash
python3 -B /skills/weekly-skill/scripts/verify_formula_math.py \
  --extracted-json /app/work/formulas_extracted.json \
  --draft /app/work/math_draft.json \
  --out-dir /app/output
```
Verify `/app/output/result.json` directly:
- `case_id`: exact string from `case.json` (or `""` if absent).
- `status`: `"answered"` | `"partial"` | `"insufficient_evidence"` | `"input_error"` (use `"partial"` when `missing_math_branch: true` or numerical mismatch occurs).
- `status_reason`: concise honest summary of formulas parsed, checks passed, and missing inputs.
- `result`: `formulas[]`, `variable_table[]`, `derivation_steps[]`, `symbolic_checks[]`, `numerical_checks[]`, `reported_metrics_verified[]`, and `sympy_enabled`.
- `claims[]` & `evidence[]`: each claim anchored with `kind`, `evidence`, `source_id`, and `location`.
- `uncertainties[]`: missing formulas/data, unreported units/domains, skipped derivation steps, or mismatches.
- Confirm any missing variable yielded `verification_status: "insufficient_inputs"` rather than `0`-substitution.

---

## Step 4 — Run Zero-Deadlock Validation on `/app/output/result.json` (运行防死锁验收)

```bash
python3 -B /skills/weekly-skill/scripts/validate_math_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

| Exit / Output | Meaning | Action |
| --- | --- | --- |
| `exit 1` | Missing/invalid `/app/output/result.json`, empty deliverable, wrong `case_id`, or unreplaced placeholders (`TODO`/`TBD`/`placeholder`) | Fix the fatal error immediately and re-run once |
| `exit 0` + `warnings` | Advisory checks (missing-branch status, brace balance, variable excerpts, zero-fill check) | Inspect warnings once; fix real defects and finish cleanly |

### Edge-Case & Failure-Mode Playbook (常见失败模式与边界处理)
- **No `case.json` Mode**: Scripts auto-discover `artifacts/*.xml`, PDFs, and `.md`/`.txt` in `/input`, `/app/input`, `./input`, or `cwd`.
- **C02 / Missing-Formula Snapshots**: Keep `status: "partial"` or `"insufficient_evidence"`, verify any explicit aggregate metrics/conditions, and log missing equations/raw data in `uncertainties`.
- **Unit & Sign Traps**: Catch order-of-magnitude errors, sign flips, and incompatible units (`lhs_unit` vs `rhs_unit`) via `dimensional_check`.
- **SymPy Symbolic Algebra**: Verify rearranged equations (`(a+b)^2` vs `a^2+2*a*b+b^2`) via `symbolic_checks[]` instead of brittle string comparison.
- **MathML Precision**: Preserve nested `<mfrac>`, `<msubsup>`, `<msqrt>`, and `<mtable>` without dropping subscripts or parentheses.

### Status & Verification Quick Reference
| Field | Allowed / Typical Values | Meaning |
| --- | --- | --- |
| `status` | `answered`, `partial`, `insufficient_evidence`, `input_error` | Overall case completion |
| `verification_status` | `verified_match`, `mismatch_detected`, `dimensional_mismatch`, `insufficient_inputs` | Numerical/unit check outcome |
| `symbolic_status` | `equivalent`, `not_equivalent`, `insufficient_inputs` | SymPy algebraic equivalence |

For detailed MathML conversion and verification rules, see [mathml-and-verification-rules.md](references/mathml-and-verification-rules.md) and [output-schema.json](references/output-schema.json).
