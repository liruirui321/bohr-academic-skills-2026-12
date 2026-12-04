---
name: formula-parser-and-math-verifier
version: 1.0.0
description: >-
  MathML/LaTeX formula parser, provenance-bound variable dictionary, step-by-step
  derivation explainer, and safe numerical substitution verifier
  (challenge-7c37626c). Parses publisher-source.xml / source-formulas.xml MathML
  trees and PDF/text formulas without losing subscripts or brackets, separates
  text-explicit vs inferred variable definitions, and preserves missing-formula
  branches honestly without fabricating equations or filling unknowns with zero.
---

# Formula Parser & Mathematical Reasoning Verifier

Follow this 5-step protocol for every case (`/input/case.json`, `task.md`, `artifacts/publisher-source.xml`, `artifacts/source-formulas.xml`, or PDF/text inputs). Work under `/app/work`, write final outputs under `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and **never reverse-engineer missing formulas or fill unknown operands with `0`**.

---

## Step 1 — Inspect MathML Artifacts, Source Text & Missing-Data Branches

Run the zero-dependency MathML & formula extractor first:
```bash
python3 -B /skills/weekly-skill/scripts/parse_mathml_and_tex.py \
  --input-dir /input \
  --out /app/work/formulas_extracted.json \
  --md-out /app/work/formulas_extracted.md
```
Confirm from `/app/work/formulas_extracted.json`:
- `case_id`, `output_contract`, and the exact mathematical questions in `task.md` (follow the actual paper's mathematical objects—never assume formulas from stale discipline tags).
- `formulas[]` converted deterministically from `artifacts/source-formulas.xml` / `artifacts/publisher-source.xml` (MathML `mfrac`, `msup`, `msub`, `msubsup`, `msqrt`, `mtable`) or text/PDF equations, retaining original `formula_id`, `source_id`, and `paragraph_id`.
- `missing_math_branch`: if the snapshot provides neither formula expressions nor recalculable raw predictions/data, **keep this missing branch explicit** (`partial` or `insufficient_evidence` / `cannot_determine` for tasks requiring missing derivations/recalculations, while still verifying reported metrics & conditions that ARE present).

---

## Step 2 — Build Provenance-Bound Variable Table (`variable_table[]`)

Following [mathml-and-verification-rules.md](references/mathml-and-verification-rules.md), map every symbol appearing in parsed formulas:
- Record `symbol`, `latex`, `meaning`, `unit` (or `"dimensionless"` / `"unreported"`), `domain_or_range`, `first_defined_locator`, and `verbatim_excerpt`.
- Strictly tag `definition_source`:
  - `text_explicit`: Defined directly in the source text.
  - `context_inferred`: Inferred unambiguously from local equation context (explain basis).
  - `unreported`: Undefined in the supplied text (do NOT guess from textbook conventions as if stated by authors).

---

## Step 3 — Decompose Derivations with Explicit Assumptions (`derivation_steps[]`)

Break multi-step derivations into checkable steps:
- `step_id`, `from_formula_id`, `to_formula_id`, `transformation`, `assumptions_and_approximations[]`, `boundary_conditions`, and `cross_formula_dependencies[]`.
- Flag any skipped algebraic step or unstated approximation in `uncertainties[]`.

---

## Step 4 — Run Safe Numerical & Structural Verification

Run the AST-safe mathematical verifier (no `eval()`) to check brace balance, symbol coverage, and numerical substitution where all operands exist in the source:
```bash
python3 -B /skills/weekly-skill/scripts/verify_formula_math.py \
  --case-json /input/case.json \
  --extracted-json /app/work/formulas_extracted.json \
  --draft /app/work/math_draft.json \
  --out-dir /app/output
```
- If all operands and units are explicitly given, verify calculated vs reported values (checking sign, unit consistency, and order of magnitude).
- If required operands or formulas are missing, emit `verification_status: "insufficient_inputs"` and `status: "partial"` (never substitute `0` for unknown inputs).

---

## Step 5 — Run 12-Point Deterministic Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_math_output.py \
  --case-json /input/case.json \
  --extracted-json /app/work/formulas_extracted.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (unbalanced LaTeX braces, missing variable definitions, ungrounded `verbatim_excerpt`, false `"success"` on `missing_math_branch`, zero-fill fabrication, or placeholders) until exit code `0`.
