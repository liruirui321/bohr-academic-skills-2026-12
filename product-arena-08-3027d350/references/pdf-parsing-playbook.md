# Scientific PDF Layout Parsing Playbook (Reading 01)

## 1. Four Core Quality Pillars

1. **Completeness (提得全)**: Extract body prose, figure/table captions, footnotes, and references verbatim without dropping lines or mixing running page headers/footers into paragraphs.
2. **Reading Order (排得对)**: Reconstruct single-column, 2-column, 3-column, and mixed spanning-block reading order so columns never interleave horizontally.
3. **Structural Decomposition (拆得清)**: Preserve section hierarchy (`heading_level`), table rows/columns/cell ownership, and mathematical/chemical notation (`α, β, γ, Δ, μ, ±, ≤, ≥, °C`, sub/superscripts, formula numbers).
4. **Verifiable Provenance & Honest Boundaries (核得回)**: Bind every claim, paragraph, table, and equation to `(source_document_id, page, block_id, verbatim_excerpt)`. Mark unreadable, encrypted, OCR-pending, or CID-garbled regions explicitly in `uncertainties`.

---

## 2. Multi-Column Reading Order Algorithm (`pdftotext -bbox-layout`)

1. Parse XHTML `<page width="W" height="H">` and `<flow>/<block>/<line>/<word>` bounding boxes.
2. Filter running chrome: lines in top 8% (`yMin < 0.08*H`) or bottom 8% (`yMax > 0.92*H`) whose digit-normalized text repeats across `>= 2` pages, or matches standalone page numbers (`^\d+$`, `^Page\s+\d+`, `^-\s*\d+\s*-$`).
3. Classify each block as **spanning** (`width > 0.60*W` or crossing `[0.44*W, 0.56*W]` center band with width `> 0.35*W`) vs **columnar**.
4. Detect column gutters on non-spanning blocks using X-coverage projection in `[0.25*W, 0.75*W]` (2-column split near `0.50*W`; 3-column split near `0.33*W` and `0.67*W`).
5. Partition the page vertically by spanning blocks into Y-bands; within each band, emit columnar blocks ordered by `(column_index, yMin, xMin)`, then emit the next spanning block.
6. Flag cross-column and cross-page paragraph continuations when a block ends without terminal punctuation (`.`, `。`, `?`, `!`, `:`) and the next reading-order prose block starts with a lowercase letter or continuation phrase.

---

## 3. Structural Elements & Edge Cases

- **Table Grid Reconstruction**: Identify table regions via captions (`^(?:Table|Tab\.|表)\s*\d+`) or consecutive lines with `>= 2` wide horizontal gaps (`> 2.2 * median_space`). Align cells to column centers and record `col_count`, `rows`, `markdown`, and `merged_cell_warning` when row widths vary.
- **Formulas & Special Characters**: Preserve Unicode Greek letters, math operators, and units verbatim. Scan for `\ufffd`, `(cid:\d+)`, and Private Use Area (`U+E000..U+F8FF`); whenever detected, attach an explicit `symbol_encoding_uncertainty` record rather than guessing.
- **Scanned Pages & OCR Fallback**: Any page with `< 40` non-whitespace extracted characters is flagged `needs_ocr: true`. If `--run-ocr` is passed and both `pdftoppm` and `tesseract` exist, render at 200 DPI and run OCR, tagging blocks with `extraction_method: "ocr"`. Otherwise mark `status: "partial"` or `"unreadable"` and list exact pages in `uncertainties`.

---

## 4. 10-Point Pre-Delivery Self-Check (`validate_parse_output.py`)

1. Valid UTF-8 JSON for `result.json` with exact `case_id` match.
2. All `output_contract` required fields and files present and non-empty.
3. Valid `status` enum (`success` | `partial` | `unreadable` | `cannot_determine` | `failed`) + non-empty `status_reason`.
4. Every item in `evidence` has valid 1-indexed `page <= page_count` and locator (`block_id`/`section`).
5. Verbatim excerpts match normalized source text (zero fabricated quotes).
6. Unreadable / OCR-required / encrypted pages force honest non-silent reporting in `uncertainties`.
7. Zero placeholder strings (`TODO`, `TBD`, `placeholder`, `lorem ipsum`).
8. Preserved special symbols/units when present in cited source blocks.
9. Structured tables have valid provenance and row consistency (or explicit merged-cell note).
10. Zero fabricated benchmark scores or external claims.
