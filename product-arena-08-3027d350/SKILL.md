---
name: scientific-pdf-layout-parser
version: 2.0.0
description: >-
  Multi-backend layout-aware scientific PDF & document parser (product-arena-08-3027d350,
  Reading 01). Reconstructs 1/2/3-column reading order, font-size section hierarchy,
  merged table grids, captions, footnotes, equation symbols/subscripts, and
  page/block provenance in one fast command (<2s), while flagging scanned, encrypted,
  or garbled regions honestly.
---

# Scientific Literature & PDF Layout Parser (V2 / 文献文档解析)

Use this **4-step workflow** to parse scientific PDFs and companion inputs cleanly, answer every question in `task.md`, and deliver a verifiable `/app/output/result.json` matching the case's live `output_contract`.

**Core Rules / 核心红线:**
1. **Final Output Path**: Always write `/app/output/result.json` (plus any files required by `case.json`'s `output_contract`). Copy `case_id` verbatim when `case.json` is present.
2. **Honor Live `output_contract`**: Inspect `output_contract` in `case.json` first. If it specifies `status: "answered|partial|insufficient_evidence|input_error"` and `claims` (`kind`, `evidence`, `source_id`, `location`), use those exact keys and enum values; otherwise use `answered`/`partial` and include both `claims` and `evidence` cleanly.
3. **Never Fabricate / 严禁编造**: Flag scanned/unreadable pages, encrypted PDFs, image-only tables, or `(cid:...)` / `\ufffd` / PUA encoding anomalies in `uncertainties`—never guess missing text or numbers.
4. **Source-Bound Provenance / 原文可核验**: Every answer, table, formula, and key claim must point back to `(source_document_id, page, block_id, verbatim_excerpt)` copied directly from parsed output.

---

## Step 1 — Auto-Discover Inputs & Run Multi-Backend Parser (自动发现并一键解析)

Run the multi-backend parser (`PyMuPDF` -> `pdfplumber` -> `pdftotext -bbox-layout` -> `pypdf`/stdlib fallback, plus `material.json`/JSON/MD/TXT). Arguments are optional—it auto-discovers `/input`, `/app/input`, `./input`, or `cwd` and works with or without `case.json`:

```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_parse_pdf.py \
  --out /app/work/parsed_document.json \
  --md-out /app/work/parsed_document.md
```
*(In local tests outside `/app`, omit `--out`/`--md-out` or pass `--input-dir input --out work/parsed_document.json`.)*

Check the JSON summary and `/app/work/parsed_document.json`:
- `case_id`, `output_contract`, `extraction_backend`, `page_count`, `encrypted`, and `unreadable_pages`.
- **Encrypted PDF (`encrypted: true`)**: Do not guess content; record `"encrypted_pdf"` in `uncertainties` and set `status` to `"input_error"` or `"partial"`.
- **Scanned / Image-Only Pages (`unreadable_pages` non-empty)**: If `pdftoppm` + `tesseract` are present, re-run with `--run-ocr` (or inspect rendered page PNGs). If OCR is unavailable or yields no legible text, record exact page numbers in `uncertainties` (`"ocr_required"`).

---

## Step 2 — Reconstruct Reading Order & Structural Elements (还原阅读顺序与结构元素)

Read `/app/work/parsed_document.md` and `/app/work/parsed_document.json` to verify all four quality pillars:
1. **Multi-Column & Spanning Order / 多栏与跨栏顺序 (排得对)**:
   - Title, authors, abstract, and full-width tables/figures stay anchored between vertical Y-bands.
   - Within 2-column or 3-column bands, text flows **column-by-column top-to-bottom** (`column_index`), never interleaving columns horizontally.
   - Running headers/footers (`running_headers_footers`) stay isolated from body prose.
   - Check `continues_from_block` and `hyphen_rejoined` for cross-column/cross-page sentence continuity.
2. **Sections & Hierarchy / 章节层级 (拆得清)**:
   - Use `headings[]` (`level`, `block_id`, `page`) preserving exact numbering (`1`, `1.1`, `A.1`, `一、`) and hierarchy depth inferred from font size and numbering.
3. **Merged Table Grids / 复杂表格 (拆得清)**:
   - Inspect `tables[]` (`rows`, `markdown`, `caption`, `merged_cell_warning`, `continues_table_num`).
   - Preserve multi-level headers, blank/merged cells, and cross-page continuations (`Table N (continued)`) verbatim.
   - If `uncertainties` flags `"image_only_table"`, mark it unparsed in `uncertainties` rather than guessing numbers.
4. **Formulas, Captions & Footnotes / 公式、题注与脚注 (提得全)**:
   - Keep Greek letters (`α, β, γ, Δ, μ`), operators (`±, ≤, ≥, ≈, →`), units (`°C`, `μm`, `mg/g`), superscripts (`^{...}`), and equation numbers `(1)` / `Eq. (2)` intact.
   - Bind figure/table captions (`captions[]`) and footnotes (`footnotes[]`) to their page and `block_id`.
   - Report any `symbol_encoding_uncertainty` (`(cid:...)`, `\ufffd`, PUA `U+E000..U+F8FF`) in `uncertainties`.

### Edge-Case & Failure-Mode Playbook (常见失败模式与边界处理)
- **Backend Chain**: Automatically picks `PyMuPDF` (font-size hierarchy + `find_tables()` + superscripts) -> `pdfplumber` -> `pdftotext -bbox-layout` -> `pypdf` -> pure-stdlib stream decoder (`<2s`, zero manual setup).
- **Mixed Formats**: If input includes `material.json`, XML, `.md`, or `.txt` alongside PDFs, the parser indexes all of them with distinct `source_document_id`s.
- **No `case.json` Mode**: Works cleanly even when `case.json` is absent—use `task.md` questions and write `/app/output/result.json`.
- **Cross-Column / Cross-Page Sentences**: Check `continues_from_block` so a split sentence is not treated as two unrelated claims.
- **Image-Only Tables**: Never guess numbers from rasterized table images; report `"image_only_table"` in `uncertainties` with page and caption provenance.
- **CID / PUA Glyphs**: Any `(cid:N)`, `\ufffd`, or private-use glyph triggers `symbol_encoding_uncertainty`—flag the exact page/block rather than silently guessing Greek letters or math operators.

---

## Step 3 — Answer Task Questions & Write `/app/output/result.json` (交付结构化结果)

Write `/app/output/result.json` (plus any companion files declared in `output_contract`) containing:
- `case_id`: exact string from `case.json` (or task identifier if `case.json` is absent).
- `status`: honor `output_contract` (`"answered"` | `"partial"` | `"insufficient_evidence"` | `"input_error"`, or `"success"` if contract explicitly asks for it). Use `"partial"` when encrypted/unreadable pages, image-only tables, or encoding corruption block part of the task.
- `status_reason`: concise honest summary of extraction coverage and limits.
- `result`:
  - `documents`: `[{source_document_id, page_count, extraction_backend, layout_types_detected}]`
  - `reading_order_blocks`: ordered blocks (`block_id`, `page`, `column_index`, `block_type`, `text`)
  - `headings`, `tables`, `equations`, `captions`, `footnotes`
  - `answers`: direct answers to every question/target in `task.md`, each citing `page` and `block_id`.
- `claims` (and/or `evidence`): provenance items with `kind` (`"direct_extract"` | `"table_value"` | `"reasonable_inference"` | `"cannot_determine"`), `evidence` / `verbatim_excerpt` (copied verbatim from parsed blocks), `source_id` / `source_document_id`, `page`, `block_id`, and `location`.
- `uncertainties`: unreadable pages, image-only tables, symbol encoding anomalies, cross-page breaks, and unreported items with `manual_review_target`.

---

## Step 4 — Run Zero-Deadlock Validation (运行防死锁验收)

```bash
python3 -B /skills/weekly-skill/scripts/validate_parse_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
*(Auto-discovers `case.json` and `parsed_document.json`; pass `--case-json` / `--parsed-json` / `--out-dir` if using custom local paths.)*

| Exit / Output | Meaning | Action |
| --- | --- | --- |
| `exit 1` | Missing/invalid `result.json`, empty deliverable, wrong `case_id`, or unreplaced placeholders (`TODO`/`TBD`/`placeholder`) | Fix the fatal error immediately and re-run once |
| `exit 0` + `warnings` | Advisory checks (style, page bounds, excerpt match, OCR/encoding notes) | Inspect warnings once; patch real mistakes and finish without retry loops |

For detailed multi-column heuristics and encoding rules, see [pdf-parsing-playbook.md](references/pdf-parsing-playbook.md) and [output-schema.json](references/output-schema.json).
