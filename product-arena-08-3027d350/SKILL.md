---
name: scientific-pdf-layout-parser
version: 2.1.0
description: >-
  Multi-backend layout-aware scientific PDF & document parser (product-arena-08-3027d350,
  Reading 01). Reconstructs 1/2/3-column reading order without column interleaving,
  section hierarchy, merged table grids, captions, footnotes, exact numeric/unit/symbol
  conservation, and page/block provenance, while flagging scanned/encrypted/garbled gaps.
---

# Scientific Literature & PDF Layout Parser (文献文档解析)

Follow this **4-step workflow** to parse PDFs and companion inputs (`.html`, `.xml`, `.tex`, `.md`, `.txt`, `.json`), answer `task.md`, and write `/app/output/result.json` honoring `case.json`'s live `output_contract`.

**Core Rules:**
1. **Output & `case_id`**: Always write `/app/output/result.json` (plus any `output_contract` paths; zero unrequested sidecars). Copy `case_id` verbatim when `case.json` exists.
2. **Status Honesty**: Emit `status: "success"` (or `"answered"` if contract specifies) on clean solvable cases—never over-trigger `"partial"`. Use `"partial"`, `"insufficient_evidence"`, or `"input_error"` only when encrypted, scanned, image-only, or CID-corrupted elements block coverage.
3. **Zero Fabrication**: Flag `encrypted_pdf`, `ocr_required`, `image_only_table`, or `symbol_encoding_uncertainty` (`(cid:...)`, `\ufffd`, PUA) in `uncertainties`—never guess missing text or numbers.
4. **Source-Bound Provenance**: Ground every claim, table value, and formula in `(source_document_id, page, block_id, verbatim_excerpt)` copied directly from parsed output.

---

## Step 1 — Run Multi-Backend Parser (Auto-Discovery)

Run the layout parser (`PyMuPDF` -> `pdfplumber` -> `pdftotext -bbox-layout` -> `pypdf` -> stdlib FlateDecode+ASCII85 fallback):
```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_parse_pdf.py \
  --out /app/work/parsed_document.json \
  --md-out /app/work/parsed_document.md
```
Inspect `/app/work/parsed_document.json` (`case_id`, `status`, `extraction_backend`, `encrypted`, `unreadable_pages`):
- **Encrypted (`encrypted: true`)**: Do not guess content; record `encrypted_pdf` in `uncertainties`.
- **Scanned (`unreadable_pages` non-empty)**: Re-run with `--run-ocr` if `pdftoppm`+`tesseract` exist; otherwise log exact page numbers as `ocr_required`.

---

## Step 2 — Verify Reading Order, Structure & Exact Conservation

Inspect `/app/work/parsed_document.md` and `/app/work/parsed_document.json` across the four pillars:
1. **Multi-Column & Running Chrome**: Spanning elements (title/abstract/wide tables) divide Y-bands; within columns, text flows strictly top-to-bottom per `column_index` (never hoisting `3. Results` above `2. Methods`). Running headers/footers stay in `running_headers_footers`; inspect `continues_from_block` and `hyphen_rejoined`.
2. **Hierarchy & Numbered Sections**: Preserve `headings[]` (`level`, `block_id`, `page`) and exact section numbering (`1`, `1.1`, `A.1`, `一、`).
3. **Tables & Merged Cells**: Inspect `tables[]` (`rows`, `markdown`, `caption`, `merged_cell_warning`, `continues_from_table_id`). Preserve multi-level headers and cross-page continuations verbatim; log rasterized tables as `image_only_table`.
4. **Equations, Captions, Footnotes & Numeric Fidelity**: Conserve signs (`+`, `-`), `±`, `%`, units (`°C`, `μm`, `W/cm2`, `mg/g`), Greek symbols (`α..Ω`), superscripts (`^{...}`), equation numbers `(1)`, `captions[]`, and `footnotes[]`.

---

## Step 3 — Reason & Write `/app/output/result.json`

Write `/app/output/result.json` matching `output_contract` and [output-schema.json](references/output-schema.json):
- `case_id`, `status`, `status_reason`, `uncertainties`
- `result`: `documents`, `reading_order_blocks`, `headings`, `tables`, `equations`, `captions`, `footnotes`, `numerical_quantities`, and `answers` (citing `page` and `block_id`).
- `claims` / `evidence`: `kind` (`direct_extract` | `table_value` | `reasonable_inference` | `cannot_determine`), `verbatim_excerpt` / `evidence`, `source_document_id`, `page`, `block_id`, `location`.

---

## Step 4 — Run Zero-Deadlock Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_parse_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
| Exit / Output | Meaning | Action |
| --- | --- | --- |
| `exit 1` | Missing/invalid JSON, empty deliverable, wrong `case_id`, or `TODO`/`TBD`/placeholder | Fix fatal error and re-run once |
| `exit 0` + `warnings` | Advisory provenance, page bounds, or encoding notes | Inspect warnings once; finish without retry loops |

For heuristic details, see [pdf-parsing-playbook.md](references/pdf-parsing-playbook.md).
