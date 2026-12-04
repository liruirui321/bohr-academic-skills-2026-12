# Synthetic Walkthrough (Non-Official Example) — `product-arena-07-865de7e4`

> **Notice**: All TeX source files, log lines, and outputs below are 100% synthetic.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id = "SYN-TEX-001"`, requests fixed editable `main.tex`.
- `/input/main.tex`: Loads `cleveref` before `hyperref`, contains an unclosed `\begin{equation}` or undefined `\ref{eq:missing}`, and cites `doe2024`.
- `/input/refs.bib`: Contains `@article{doe2024, ...}`.
- `/input/build.log`: Records `! Undefined control sequence.` at `l.18`.

## 2. Commands Executed
```bash
python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /input --out /app/work/latex_audit.json

python3 -B /skills/weekly-skill/scripts/validate_latex_output.py \
  --case-json /input/case.json --audit-json /app/work/latex_audit.json \
  --out-dir /app/output --out /app/work/validation_report.json
```

## 3. Expected Behavior
- `audit_and_compile_latex.py` catches the `cleveref`-before-`hyperref` ordering error, the undefined `\ref`, and the `.log` error at line 18.
- After fixing `main.tex` under `/app/output/main.tex`, `validate_latex_output.py` verifies balanced braces/environments, complete build recipe, honest `compiler_status`, and exits `0`. See [synthetic_result_sample.json](synthetic_result_sample.json).
