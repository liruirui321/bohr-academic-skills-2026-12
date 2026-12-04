---
name: latex-writing-compiler
version: 1.0.0
description: >-
  Source-grounded LaTeX Writing & Compilation skill (product-arena-07-865de7e4,
  Writing 13). Audits multi-file .tex/.bib/.cls/.sty projects and .log/.blg outputs,
  pinpoints all compile errors by file/line/root-cause without stopping at the first
  cascade error, enforces package load ordering (hyperref/cleveref), math/table/cross-ref
  hygiene, runs multi-pass compilation when TeX tools are available, delivers clean
  editable .tex files with reproducible build recipes, and never fakes compile success.
---

# LaTeX Writing & Compilation (`product-arena-07-865de7e4`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, `.tex`, `.bib`, `.cls`/`.sty`, figures, and `.log`/`.blg` build logs). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` and editable `.tex`/`.bib` source files), and never fabricate compile success or missing software state.

---

## Step 1 — Inventory Project Structure, Tooling & Root-Cause Logs

Run the zero-dependency LaTeX auditor first:
```bash
python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /input \
  --out /app/work/latex_audit.json
```
Confirm from `/app/work/latex_audit.json`:
- `project_inventory`: `main_tex`, `tex_files`, `bib_files`, `cls_sty_files`, `document_classes`, `packages_order`.
- `tools_available`: whether `pdflatex`, `xelatex`, `lualatex`, `latexmk`, `bibtex`, `biber`, `pdftoppm` exist in PATH.
- `compile_diagnostics[]`: **all** static syntax issues, package-order hazards (`cleveref` before `hyperref`, `fontspec`/`xeCJK`/`ctex` engine mismatch), undefined `\ref`/`\cite`, and `.log` errors.

---

## Step 2 — Fix Root Causes Across Structure, Math, Tables & References (改得对)

Apply targeted edits to a clean working copy under `/app/work/fixed_src`:
1. **Package order**: Load `amsmath`, `geometry`, `natbib`, `booktabs`, `algorithm` before `hyperref`, and load `cleveref` **after** `hyperref`.
2. **Engine alignment**: Use `xelatex`/`lualatex` when `fontspec`, `xeCJK`, or system-font `ctex` is used; use `pdflatex` otherwise.
3. **Math & Tables**: Replace deprecated `$$...$$` with `\[...\]` or `align`; ensure `\label`/`\eqref` pairs exist; use `booktabs` (`\toprule`/`\midrule`/`\bottomrule`) and proper column widths (`tabularx` / `p{...}`) instead of shrinking illegible tables with `\resizebox`.
4. **Cross-refs & `.bib`**: Resolve every undefined `\ref` and `\cite` against existing `\label` and `.bib` entries, or flag missing keys in `uncertainties[]` without inventing references.

---

## Step 3 — Compile Multi-Pass & Render Inspection Previews (编译得通)

If a TeX compiler is available, run multi-pass compilation (`--compile --work-dir /app/work`) on `/app/work/fixed_src`:
```bash
python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /app/work/fixed_src \
  --compile \
  --work-dir /app/work \
  --out /app/work/latex_compile_audit.json
```
- When TeX compiles cleanly, inspect rendered PDF/PNG pages (`pdftoppm -png`) for overflow or clipping.
- When TeX is missing (`compiler_unavailable`) or fails due to missing `.cls`/fonts, report `compiler_status` honestly—**never set `compile_passed: true` without a verified exit-0 compiler run**.

---

## Step 4 — Deliver Editable `.tex` Sources, Build Recipe & `/app/output/result.json` (交得可用 · 复现得了)

Copy clean, editable `.tex` (and `.bib` / compiled `.pdf` preview if produced) into `/app/output/` and write `/app/output/result.json` containing:
- `case_id` and all `output_contract` fields.
- `result`: `project_inventory`, `compile_status`, `compile_diagnostics`, `cross_ref_and_bib_audit`, `editable_tex_files`, `reproducible_build_recipe` (`engine`, `passes`, `commands`, `required_packages`), and `change_log`.
- `evidence[]` (verbatim excerpts from `/input` `.tex`/`.log`), `status`, `status_reason`, `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_latex_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/latex_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (fake `compile_passed`, unbalanced `.tex` braces/environments, missing editable `.tex`, incomplete build recipe, ungrounded `verbatim_excerpt`, or placeholder text) until exit code `0`.

For package conflict matrices and table/math rules, read [latex-playbook.md](references/latex-playbook.md).
