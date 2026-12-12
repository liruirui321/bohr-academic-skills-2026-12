---
name: latex-writing-compiler
version: 2.1.0
description: >-
  Source-grounded LaTeX Writing & Compilation skill (product-arena-07-865de7e4,
  Writing 13). Auto-discovers .tex/.bib/.cls/.sty/.log/.blg projects, pinpoints all
  syntax, math, bare _/&/%, tabular-column, duplicate-label, package-order, graphic-path,
  and cross-ref root causes in one pass, runs multi-pass pdflatex/xelatex/bibtex/biber
  compilation with honest fallback diagnostics, and delivers editable .tex + result.json.
---

# LaTeX Writing & Compilation (`product-arena-07-865de7e4`)

Follow this **4-step protocol** for any LaTeX writing, debugging, template-adaptation, or compilation task. Scripts auto-discover `/input`, `/app/input`, `./input`, `./materials`, or `.` when `--input-dir` or `--case-json` is omitted, and default outputs to `/app/output` (or `./output` locally). Never fabricate `compile_passed: true` or invent missing references/figures.

---

## Step 1 — Audit Project Graph, Logs & Tooling (全量定位根因)

Run the zero-dependency auditor (flags optional via path auto-discovery):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --out /app/work/latex_audit.json
```
Inspect `latex_audit.json` for:
- `project_inventory`: `main_tex`, `\input`/`\include` graph, `.bib`, `.cls`/`.sty`, `packages_order`, `tools_available`.
- `compile_diagnostics[]`: unbalanced `{}` / `\begin...\end`, unclosed `\[...\]` / `\(...\)`, `$$...$$`, bare `_`/`&`/`%` outside math/tabular/comments, `tabular` column count mismatches (`p{}`, `*{n}{}`, `\multicolumn`), duplicate `\label`, package load-order (`cleveref` before `hyperref`; `natbib`+`biblatex`), engine mismatch (`fontspec`/`xeCJK`/`ctex` -> `xelatex`), missing `\input`/figures, and all `.log`/`.blg` errors.
- `cross_ref_and_bib_audit`: `duplicate_labels`, `undefined_refs`, `undefined_cites`, `uncited_bib_keys` (ignoring BibTeX `@comment`/`@preamble`/`@string`).

---

## Step 2 — Fix Source Root Causes in Clean Working Copy (改得对 · 保留事实)

Copy the source project to `/app/work/fixed_src` (or `work/fixed_src`) and apply targeted fixes:
1. **Preamble & Package Order**: Load `amsmath`, `amssymb`, `geometry`, `graphicx`, `booktabs`, `tabularx`, `natbib`, `algorithm` **before** `hyperref`; load `cleveref` **strictly after** `hyperref`. Use `xelatex` when `fontspec`/`xeCJK`/`ctex` is present.
2. **Math, Escaping & Tables**: Replace `$$...$$` with `\[...\]`/`align`; escape literal `\_`, `\&`, `\%`; ensure `&` counts (with `\multicolumn`) match `tabular` column specs; prefer `booktabs` + `tabularx`/`p{...}` over `\resizebox`.
3. **Cross-References & Missing Assets**: Deduplicate `\label` keys and align `\ref`/`\cite` against real `.bib` entries. If a cited key or figure is genuinely absent, **never invent it**—record it in `uncertainties[]` and `change_log[]`.

---

## Step 3 — Multi-Pass Compile & Emit Contract Deliverables (编译得通 · 交得可用)

Run multi-pass compilation (`engine -> bibtex/biber -> engine -> engine`) and emit deliverables:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /app/work/fixed_src --compile --work-dir /app/work \
  --out /app/work/latex_compile_audit.json --emit-result --out-dir /app/output
```
- Deliver `result.json` + all fixed `.tex`/`.bib` files (and `.pdf` when compiled) honoring every `case.json["output_contract"]` field, with symmetric top-level keys and zero unrequested `.tar.gz`/`.png` sidecars.
- Set `compile_passed: true` and `status: "success"` (`uncertainties: []`) **only** when the live compiler exited `0`, produced non-empty `.pdf`, and left `0` errors/unresolved refs; if TeX binaries (`compiler_unavailable`) or third-party `.cls`/fonts are absent, set `status: "partial"` (never crash), and `"cannot_determine"` when zero `.tex` sources exist.

---

## Step 4 — Verify Deliverables Without Deadlocks (复核交付)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_latex_output.py \
  --audit-json /app/work/latex_compile_audit.json --out /app/work/validation_report.json
```
- **Exit `1` (blocking)**: missing/invalid `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, or placeholder text (`TODO`/`TBD`/`FIXME`/`lorem ipsum`).
- **Exit `0` (`warnings[]`)**: review brace/env balance or excerpt grounding warnings.

## Reference Map

- [references/latex-playbook.md](references/latex-playbook.md): package-order matrix, `booktabs`/`tabularx`, math/CJK engine rules.
- [references/error-taxonomy.json](references/error-taxonomy.json): diagnostic categories & remediation rules.
- [references/output-schema.json](references/output-schema.json): full `result.json` schema.
- Inline TeX (`latex_source`/`tex_content`) in `case.json` is automatically materialized when no `.tex` file is present.
