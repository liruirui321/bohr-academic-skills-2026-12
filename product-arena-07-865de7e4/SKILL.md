---
name: latex-writing-compiler
version: 2.1.0
description: >-
  Source-grounded LaTeX Writing & Compilation skill (product-arena-07-865de7e4,
  Writing 13). Performs deterministic static audits (braces, environments, duplicate
  labels, undefined refs/cites, unescaped _/&/% outside math, tabular column parity,
  package order) + .log/.blg root-cause parsing, runs multi-pass pdflatex/xelatex +
  bibtex/biber when installed, and delivers editable .tex + /app/output/result.json
  without fabricating compilation success.
---

# LaTeX Writing & Compilation (`product-arena-07-865de7e4`)

Follow this 4-step protocol for `/input/case.json`, `/input/task.md`, and `.tex`/`.bib`/`.cls`/`.sty`/`.log`/`.blg` projects. Work under `/app/work`, write final deliverables to `/app/output` (`result.json` with exact `case_id`, `output_contract` fields, and editable `.tex`/`.bib`—zero unrequested sidecars), and never fabricate `compile_passed: true` or invent missing references.

---

## Step 1 — Audit Project Structure, Syntax & Logs

Run the deterministic zero-dependency auditor:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /input --case-json /input/case.json --out /app/work/latex_audit.json
```
Inspect `latex_audit.json` for:
1. **`project_inventory`** & **`tools_available`**: `main_tex`, `\input` subfiles, `.bib`, `.cls`/`.sty`, figures, and installed TeX binaries (`pdflatex`, `xelatex`, `lualatex`, `latexmk`, `bibtex`, `biber`).
2. **`compile_diagnostics[]`**: unbalanced `{}` / `\begin{...}...\end{...}`, unclosed `\[...\]` / `\(...\)` / `$`, unescaped `_` or `&` or `%` outside math/tables, `tabular` column count mismatches, package load-order conflicts (`cleveref` before `hyperref`; `natbib` + `biblatex`), missing `\input`/figures, and all `.log`/`.blg` errors.
3. **`cross_ref_and_bib_audit`**: `duplicate_labels`, `undefined_refs`, `undefined_cites`, `uncited_bib_keys`.

---

## Step 2 — Fix Source Root Causes in `/app/work/fixed_src`

Copy the project to `/app/work/fixed_src` and apply targeted fixes preserving all source facts and numbers:
1. **Preamble & Engine**: load `amsmath`, `geometry`, `graphicx`, `booktabs`, `tabularx`, `natbib`, `algorithm` before `hyperref`; load `cleveref` **after** `hyperref`. Use `xelatex` when `fontspec`/`xeCJK`/`ctex` is present.
2. **Math, Special Chars & Tables**: replace `$$...$$` with `\[...\]` or `align`; escape literal `\_`, `\&`, `\%` in prose; match `tabular`/`tabularx` `&` column counts to column specs using `booktabs` instead of `\resizebox`.
3. **Labels & Citations**: resolve duplicate `\label`s and typoed `\ref`/`\eqref`/`\cite` keys; log genuinely missing figures/`.bib`/`.cls` entries in `uncertainties[]` without inventing them.

---

## Step 3 — Multi-Pass Compile & Emit `/app/output/result.json`

Run multi-pass compilation and contract emission:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /app/work/fixed_src --case-json /input/case.json \
  --compile --work-dir /app/work --out /app/work/latex_compile_audit.json \
  --emit-result --out-dir /app/output
```
- **Honest compiler reporting**: set `compile_passed: true` only when the live compiler exited `0`, produced a non-empty `.pdf`, and left `0` `.log`/`.blg` errors. When TeX binaries are absent (`compiler_unavailable`), never fake `compile_passed: true`; set `status: "success"` if static audit cleanly verifies all `.tex`/`.bib` deliverables (`0` unresolved errors), or `"partial"` when unresolved errors/missing files remain.
- Record every fix in `change_log[]`, verbatim `.tex`/`.log` excerpts in `evidence[]`, and exact `reproducible_build_recipe`.

---

## Step 4 — Zero-Deadlock Validation Before Delivery

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_latex_output.py \
  --case-json /input/case.json --audit-json /app/work/latex_compile_audit.json \
  --out-dir /app/output --out /app/work/validation_report.json
```
Resolve any fatal `exit 1` error (missing/invalid `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, placeholder stub, or fabricated `compile_passed`); review advisory `warnings[]` (`exit 0`).

---

## Reference Map
- [latex-playbook.md](references/latex-playbook.md): package-order matrix, `booktabs`/`tabularx` patterns, math/CJK rules.
- [error-taxonomy.json](references/error-taxonomy.json): diagnostic categories & remediation rules.
- [output-schema.json](references/output-schema.json): full `result.json` output contract schema.
