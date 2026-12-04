# Scientific PDF Layout Parsing Playbook (V2 / Reading 01)

## 1. Multi-Backend Extraction Priority
1. **`PyMuPDF` (`fitz`)**: Preferred primary backend. Extracts span font sizes (`body_font_size` median), bold flags, superscript flags (`flags & 1` -> `^{...}`), ruled/borderless `find_tables()`, and embedded image counts (`image_count`).
2. **`pdfplumber`**: Secondary word-bbox and layout backend when PyMuPDF is absent.
3. **`pdftotext -bbox-layout`**: Poppler XHTML word/line bounding-box stream fallback.
4. **`pypdf` / Pure-stdlib zlib stream parser**: Zero-dependency fallback for simple/synthetic PDFs, plus native parsers for `material.json`, `.md`, and `.txt`.

## 2. Multi-Column Reading Order & Running Chrome
- **Running Header/Footer Isolation**: Lines in the top 8% (`yMin < 0.08*H`) or bottom 8% (`yMax > 0.92*H`) whose digit-normalized text repeats across `>= 2` pages, or standalone page numbers, are moved to `running_headers_footers` so they never interrupt body sentences.
- **Spanning vs Columnar Partition**: Blocks wider than `0.60*W` or crossing detected column gutters (`0.50*W` for 2-col, `0.33*W` & `0.67*W` for 3-col) act as vertical band dividers. Within each band, lines read strictly `(column_index, yMin, xMin)`.
- **Continuations & De-hyphenation**: Line-end soft hyphens before lowercase continuations are rejoined (`hyphen_rejoined: true`), and unfinished sentences across columns or pages record `continues_from_block`.

## 3. Structural Elements & Encoding Fidelity
- **Tables**: `PyMuPDF.find_tables()` or bbox gap clustering reconstructs `rows[][]` and `markdown`, setting `merged_cell_warning: true` on uneven/merged cells and `continues_table_num` on `Table N (continued)`. If a table caption appears on a page with embedded images and zero extractable tables, `image_only_table` is logged.
- **Symbols & Anomalies**: Greek letters, operators, units, and superscripts are preserved verbatim. Any `(cid:\d+)`, `\ufffd`, or PUA (`U+E000..U+F8FF`) emits `symbol_encoding_uncertainty`.

## 4. Zero-Deadlock Validation (`validate_parse_output.py`)
- **Exit 1 ONLY on**: missing/invalid `result.json`, empty deliverable (or missing required `output_contract` file path), `case_id` mismatch when `case.json` specifies one, or unreplaced placeholder strings (`TODO`, `TBD`, `FIXME`, `placeholder`, `lorem ipsum`).
- **Exit 0 with `warnings`**: advisory checks on `claims`/`evidence` formatting, page bounds, verbatim substring match, and OCR/encoding honesty.
