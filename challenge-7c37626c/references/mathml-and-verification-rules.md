# MathML Conversion, Variable Provenance & Missing-Branch Rules

## 1. Deterministic MathML -> LaTeX Preservation ("认得准")
- `<mfrac><num/><den/></mfrac>` -> `\frac{num}{den}` (always wrap numerator & denominator cleanly).
- `<msup><base/><sup/></msup>` -> `{base}^{sup}`, `<msub><base/><sub/></msub>` -> `{base}_{sub}`, `<msubsup>` -> `{base}_{sub}^{sup}`.
- `<msqrt>` -> `\sqrt{...}`, `<mroot><base/><idx/></mroot>` -> `\sqrt[idx]{base}`.
- `<mover>`, `<munder>`, `<munderover>` -> handle `\hat`, `\bar`, `\vec`, `\sum_{}^{}`, `\int_{}^{}`, `\prod_{}^{}`.
- `<mtable>` -> `\begin{matrix} ... \end{matrix}` preserving row (`mtr`) and column (`mtd`) alignment.
- Retain original `formula_id` / XML `id` attribute and raw MathML snippet in intermediate work files for auditability.

## 2. Variable Definition Provenance ("讲得清")
- `text_explicit`: Explicitly defined in paper text ("where $\eta$ is the thermal efficiency (%)"). Must attach `verbatim_excerpt` and `locator`.
- `context_inferred`: Clear from surrounding equation units/labels; state inference basis explicitly.
- `unreported`: Symbol appears in formula without definition in supplied text. Never claim it is author-defined; record in `uncertainties[]`.

## 3. Derivations & Safe Numerical Checks ("推得顺" / "算得回")
- Every derivation step lists `assumptions_and_approximations[]` and `boundary_conditions`.
- Numerical checks use a restricted Python `ast` evaluator supporting `+`, `-`, `*`, `/`, `**`, unary `-`, and standard `math` functions (`sin`, `cos`, `tan`, `exp`, `log`, `log10`, `sqrt`, `pi`, `e`)—never arbitrary `eval()`.
- Report `computed_value`, `reported_value`, `abs_error`, `rel_error`, and `order_of_magnitude_match`.

## 4. Missing Formula / Missing Raw Data Branch
- If the input snapshot contains neither formula expressions (`source-formulas.xml` / display equations) nor recalculable per-item raw data:
  - Set `missing_math_branch: true`.
  - Verify only explicitly reported aggregate metrics and conditions (`reported_metrics_verified[]`).
  - Report `status: "partial"` or `"insufficient_evidence"` (or `"cannot_determine"`) for missing derivations/recalculations.
  - **Strictly forbidden**: reverse-engineering unstated formulas or substituting `0` for unknown variables.
