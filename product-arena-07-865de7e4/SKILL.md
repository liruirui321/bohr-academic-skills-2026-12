---
name: latex-writing-compiler
version: 2.0.0
description: >-
  Source-grounded LaTeX Writing & Compilation skill (product-arena-07-865de7e4,
  Writing 13). Auto-discovers .tex/.bib/.cls/.sty/.log/.blg projects, pinpoints all
  syntax, math, package-order, table, graphic-path, and cross-ref root causes in one
  pass, runs a clean multi-pass pdflatex/xelatex/bibtex/biber compile loop with honest
  fallback diagnostics, and delivers editable .tex + /app/output/result.json honoring
  all live output_contract fields.
---

# LaTeX Writing & Compilation (`product-arena-07-865de7e4`, V2)
# LaTeX 写作与编译：编译得通 · 改得对 · 交得可用 · 复现得了

Follow this **4-step protocol** for any LaTeX writing, fixing, template-adaptation, or compilation task. Scripts auto-discover `/input`, `/app/input`, `./input`, or `.` when `--input-dir` is omitted, and default outputs to `/app/output` (or `./output` locally). Never fabricate `compile_passed: true` or invent missing references.

---

## Step 1 — Audit Project Structure, Logs & Tooling (全量定位根因)

Run the fast (`< 2s`) deterministic auditor to inventory `.tex`/`.bib`/`.cls`/`.sty`/figures and parse **all** `.log`/`.blg` errors without stopping at the first cascade error:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --out /app/work/latex_audit.json
```
*(In a local non-`/app` workspace, use relative paths `skills/weekly-skill/scripts/...` and `--work-dir work --out work/latex_audit.json`.)*

Inspect `latex_audit.json` for:
1. **`project_inventory`**: `main_tex`, `\input`/`\include` subfiles, `.bib`, `.cls`/`.sty`, `asset_files`, `document_classes`, and `packages_order`.
2. **`tools_available`**: availability of `pdflatex`, `xelatex`, `lualatex`, `latexmk`, `bibtex`, `biber`, `pdftoppm`.
3. **`compile_diagnostics[]`**:
   - Unbalanced `{}` braces, unclosed `\begin{...}...\end{...}`, unclosed `\[...\]` / `\(...\)`, odd `$`, deprecated `$$...$$`.
   - Package load-order conflicts (`cleveref` before `hyperref`; `amsmath`/`geometry`/`natbib`/`booktabs`/`algorithm` after `hyperref`; `natbib` + `biblatex`; `subfigure` + `subcaption`).
   - Engine mismatch (`fontspec` / `xeCJK` / `ctex` requiring `xelatex` or `lualatex`).
   - Missing `\input` subfiles, missing `\includegraphics` figure files, `\resizebox` distortion on tables.
   - All `.log` `! ` / `-file-line-error` errors + `.blg` BibTeX/Biber errors/warnings + `Overfull \hbox`.
4. **`cross_ref_and_bib_audit`**: exact `undefined_refs`, `undefined_cites`, and `uncited_bib_keys`.

---

## Step 2 — Fix Source Root Causes in Clean Working Copy (改得对 · 保留事实)

Copy the source project to `/app/work/fixed_src` (or `work/fixed_src`) and apply targeted, verifiable edits:

1. **Preamble & Package Order (导言区与宏包顺序)**:
   - Load layout/math/table/bib/algo packages **before** `hyperref`: `amsmath`, `amssymb`, `geometry`, `graphicx`, `booktabs`, `tabularx`, `natbib`, `algorithm`.
   - Load `hyperref` near the end of the preamble, and load `cleveref` **strictly after** `hyperref`.
   - Use `xelatex` when `fontspec`, `xeCJK`, or system-font `ctex` is present; use `pdflatex` for standard Latin templates unless the template specifies `lualatex`/`xelatex`.
2. **Math & Symbols (数学公式与符号)**:
   - Replace `$$...$$` with `\[...\]` or `align` / `equation` environments; match every `\eqref`/`\ref` to an existing `\label`.
   - Preserve exact mathematical symbols, subscripts, units (upright `\mathrm{...}` or `siunitx`), and numerical values from the source draft.
3. **Tables & Floats (表格与浮动体)**:
   - Use `booktabs` (`\toprule`, `\midrule`, `\bottomrule`) and `tabularx` / `p{...}` width-controlled columns instead of `\resizebox{\textwidth}{!}{...}` shrinking text below readability.
   - Verify `&` column separators match the tabular column spec and avoid `Overfull \hbox`.
4. **Cross-References, Figures & Citations (交叉引用与文献)**:
   - Fix typos in `\ref`/`\cite` keys against existing `\label` and `.bib` entries.
   - If a cited key or figure file is genuinely absent from `/input`, **do not invent it**—log it explicitly in `uncertainties[]` and `change_log[]`.

---

## Step 3 — Multi-Pass Compile & Emit `/app/output/result.json` (编译得通 · 交得可用)

Run the live multi-pass compile loop (`engine -> bibtex/biber -> engine -> engine`) and emit `/app/output/result.json` + editable `.tex`/`.bib` (plus `.pdf` and PNG page previews when compiled):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /app/work/fixed_src \
  --case-json /input/case.json \
  --compile \
  --work-dir /app/work \
  --out /app/work/latex_compile_audit.json \
  --emit-result \
  --out-dir /app/output
```

### Mandatory Output Rules (`/app/output/result.json` & Deliverables)
1. **Always write `/app/output/result.json`** (or `<out-dir>/result.json`) preserving exact `case_id` and **every field in live `case.json["output_contract"]`** (such as `deliverable`, `preserved_facts`, `evidence_map`, `change_log`, or any custom path/fields).
2. **Deliver editable sources**: copy all fixed `.tex` and `.bib` files into `/app/output/` (never deliver only a PDF or pasted snippet).
3. **Enrich `change_log[]` and `evidence[]`**: record every root-cause fix (`file`, `line`, `before`, `after`, `reason`) and verbatim excerpts from input `.tex`/`.log` in `evidence[]`.
4. **Honest compiler reporting (禁止伪造编译成功)**:
   - Only set `compile_passed: true` and `status: "success"` when the live multi-pass compiler exited `0`, produced a non-empty `.pdf`, and left `0` errors in the fresh `.log`.
   - If TeX binaries are absent (`compiler_unavailable`) or a third-party `.cls`/system font is missing, set `status: "partial"`, record the exact missing dependency in `uncertainties[]`, and still deliver balanced, audited `.tex` + `reproducible_build_recipe`.

---

## Step 4 — Verify Deliverables Without Deadlocks (复核交付)

Run the zero-deadlock validator:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_latex_output.py \
  --audit-json /app/work/latex_compile_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

- **Exit `1` (blocking)**: missing/invalid `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, or placeholder text (`TODO`/`TBD`/`FIXME`/`lorem ipsum`). Fix immediately.
- **Exit `0` with `warnings[]`**: inspect any reported `.tex` brace/env warning, missing recipe field, or excerpt note and polish if within budget.

---

## Reference Map & Fallback Rules

- [references/latex-playbook.md](references/latex-playbook.md): package-order matrix, `booktabs`/`tabularx` patterns, math/CJK engine rules.
- [references/error-taxonomy.json](references/error-taxonomy.json): diagnostic categories & remediation rules.
- [references/output-schema.json](references/output-schema.json): full `result.json` schema.
- **If input layout varies** (e.g., nested `src/` or inline TeX inside `case.json`): `audit_and_compile_latex.py` auto-discovers nested `.tex` files and materializes inline `latex_source`/`tex_content`.
