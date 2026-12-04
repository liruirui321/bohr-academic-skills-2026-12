---
name: scientific-pdf-layout-parser
version: 1.0.0
description: >-
  Layout-aware scientific document and PDF parser skill (product-arena-08-3027d350,
  Reading 01). Reconstructs multi-column reading order, strips running headers/footers,
  preserves section hierarchy, table cell grids, equation symbols/subscripts, and
  verbatim page/block provenance, while honestly flagging scanned, encrypted, or
  garbled regions instead of guessing.
---

# Scientific Literature & PDF Layout Parser (Reading 01)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied PDF or text documents). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate unreadable or missing content.

---

## Step 1 — Inspect Input Boundary, Contract & Tooling

Run the zero-dependency layout parser and case inspector first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_parse_pdf.py \
  --input-dir /input \
  --out /app/work/parsed_document.json \
  --md-out /app/work/parsed_document.md
```
Confirm from `/app/work/parsed_document.json`:
- `case_id`, `output_contract`, and the exact task questions/extraction targets from `task.md` and `case.json`.
- Available runtime PDF/OCR tools (`pdftotext`, `pdfinfo`, `pdftoppm`, `tesseract`), page count, encryption status, and whether any pages are flagged `needs_ocr: true` or `encoding_issues`.
- If scanned/image-only pages exist (`needs_ocr: true`) and `pdftoppm` + `tesseract` are available, re-run with `--run-ocr` (or inspect rendered page PNGs directly); if OCR is unavailable or fails, record the exact page numbers as `"ocr_required"` / `"unreadable"` in `uncertainties`—**never guess missing text**.

---

## Step 2 — Reconstruct True Multi-Column Reading Order & Exclude Running Chrome

Use the bounding-box column-ordered stream in `/app/work/parsed_document.json` / `parsed_document.md`:
- Verify spanning elements (title, authors, abstract, full-width figures/tables) remain anchored in vertical order, while 2-column or 3-column bands read **column-by-column top-to-bottom** (never interleaving left and right columns across the same y-band).
- Keep `running_header` and `running_footer` (journal headers, DOIs repeated on margins, page numbers) **separate from body paragraphs** while retaining them in metadata.
- Rejoin cross-column and cross-page split paragraphs cleanly (`continues_from_block`), removing soft line-break hyphens only when verified against word boundaries.

---

## Step 3 — Parse Structural Elements (Sections, Tables, Formulas, Captions, Footnotes)

For every structural element required by the task:
1. **Sections & Hierarchy**: Preserve exact heading numbering (`1`, `1.1`, `A.1`, `一、`) and `heading_level`.
2. **Tables**: Reconstruct row/column grids from `xMin`/`xMax` intervals (`tables[]`); explicitly mark `colspan`/`rowspan`, merged headers, multi-page table continuations (`Table 1 (continued)`), or image-only tables that cannot be text-parsed.
3. **Formulas & Special Characters**: Preserve Greek letters (`α, β, γ, Δ, μ`), operators (`±, ≤, ≥, ≈, →`), degrees/units (`°C`, `μm`, `mg·L⁻¹`), subscripts/superscripts (`x_i`, `T^2`), and formula numbers `(1)` / `Eq. (2)`. Flag any `(cid:...)`, `\ufffd`, or PUA glyphs in `uncertainties` as `"symbol_encoding_uncertainty"`.
4. **Captions, Footnotes & References**: Extract verbatim and link captions (`Fig. N`, `Table N`) and footnotes to their pages and block IDs.

---

## Step 4 — Answer Questions & Assemble `/app/output/result.json` with Verifiable Provenance

Write `/app/output/result.json` (plus any markdown/JSON files required by `output_contract`) containing:
- `case_id`: exact match from `/input/case.json`.
- All `output_contract` fields required by the case.
- `result`: structured parsed document, tables, formulas, headings, and/or question answers requested by `task.md`.
- `evidence`: array of provenance records, each containing `claim_or_element_id`, `source_document_id`, `page` (1-indexed integer), `block_id`, `section`, `locator`, and `verbatim_excerpt` copied directly from the parsed source (never paraphrased inside `verbatim_excerpt`).
- `status`: one of `"success"`, `"partial"`, `"unreadable"`, `"cannot_determine"`, `"failed"` with honest `status_reason`.
- `uncertainties`: explicit list of unreadable pages, image-only tables, garbled glyphs, unreported fields, or material conflicts, including human-handoff guidance (`manual_review_target`).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_parse_output.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_document.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (missing `case_id` or `output_contract` deliverable, out-of-range page numbers, ungrounded/fabricated `verbatim_excerpt`, false `"success"` status when unreadable/OCR-required pages exist, garbled symbols, or placeholder text) until exit code `0`.

For detailed layout rules, multi-column heuristics, and edge-case recovery, read [pdf-parsing-playbook.md](references/pdf-parsing-playbook.md).
