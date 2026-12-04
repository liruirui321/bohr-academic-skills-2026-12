# LaTeX Writing & Compilation Playbook (`product-arena-07-865de7e4`)

## 1. Four Core Objectives (编译得通 · 改得对 · 交得可用 · 复现得了)

1. **编译得通 (Root-Cause Diagnostics & Multi-Pass Convergence)**
   - Never stop at the first cascade error in a `.log` file; parse every `! ...` error, `l.<line>`, undefined reference/citation, and overfull box warning across `.log` and `.blg`.
   - Select the right engine automatically (`xelatex` / `lualatex` when `fontspec`, `xeCJK`, or `ctex` with system fonts are present; `pdflatex` otherwise) and run the proper pass sequence (`engine -> bibtex/biber -> engine -> engine` or `latexmk`).
   - If no TeX engine is installed in the environment, report `compiler_status: "compiler_unavailable"` honestly—**never claim `compile_passed: true` without an actual compiler run**.

2. **改得对 (Math, Tables, Cross-Refs, Template Compliance)**
   - **Package Order**: Load `hyperref` late (after `amsmath`, `natbib`, `geometry`, `booktabs`, `algorithm`), and load `cleveref` **after** `hyperref`.
   - **Math Equations**: Use `align` / `equation` (avoid deprecated `$$...$$`), pair `\label{eq:...}` with `\eqref{eq:...}`, and format units/operators upright (`\mathrm{...}`, `\operatorname{...}`).
   - **Tables & Floats**: Use `booktabs` (`\toprule`, `\midrule`, `\bottomrule`), specify proper `tabularx` / `p{...}` column widths instead of shrinking unreadable tables with `\resizebox`, and avoid `H`-only float lockups when `htbp` works.
   - **Cross-Refs & Citations**: Verify every `\ref`/`\eqref`/`\cref` resolves to an existing `\label` and every `\cite` resolves to a `.bib` entry (or `\bibitem`).

3. **交得可用 (Clean, Editable `.tex` Source)**
   - Deliver clean, well-structured, editable `.tex` source files (and `.bib` if edited) under `/app/output`, never a raw PDF/screenshot alone or an uncompilable snippet.
   - If TeX compiles in `/app/work`, copy/render PDF/PNG previews for visual inspection alongside the editable `.tex` deliverables.

4. **复现得了 (Reproducible Build Recipe)**
   - Record exact TeX engine, required packages/classes, fonts, pass sequence, and CLI commands in `reproducible_build_recipe` so another researcher reproduces the identical PDF.
