# Research Knowledge-Base QA Playbook (`challenge-80dd5ddc` — v2.0.0)

## 1. Six Mandatory Inventory Dimensions
Every KB inventory must account for:
1. `file_type` (`.md`, `.txt`, `.docx`, `.pdf`, `.csv`, `.tsv`, `.json`, `.jsonl`, `.yaml`, etc.)
2. `metadata` (size, SHA-256 prefix, extracted title/headings if available)
3. `directory_hierarchy` (exact relative path under `/input`)
4. `duplicates` (exact SHA-256 matches in `duplicate_groups[]` + normalized aliases in `alias_equivalence_map[]`)
5. `version_lineage` (`v1`, `v2`, `draft`, `final`, `revised`, `amended`, `初稿`, `终稿`, `修订版`, with `numeric_diffs[]` and `claim_diffs[]`)
6. `permissions_and_readability` (`readable`, `unreadable_permission`, `encrypted`, `needs_ocr`, `empty`, `parse_error` summarized in `boundary_diagnostics`)

## 2. Multi-Format Chunking & CJK+EN Retrieval
- **`.md` / `.txt` / `.yaml` / `.json`**: chunked by Markdown headings and paragraph boundaries with exact `line=A-B` or `section=<heading>; line=A-B` locators.
- **`.docx`**: parsed via stdlib `zipfile` + `word/document.xml` (`para=A-B`), covering body paragraphs and table cells.
- **`.pdf`**: extracted via `pdftotext` (with `fitz`/PyMuPDF fallback), encrypted check via `pdfinfo`, and `< 40` non-whitespace char scanned PDFs flagged as `needs_ocr` (`page=N`).
- **`.csv` / `.tsv`**: row-batched with preserved column headers (`row=A-B`).
- **BM25 Tokenization**: ASCII/alphanumeric terms + CJK unigrams and overlapping bigrams (`tokenize()`), avoiding the single-sentence CJK token collapse bug.

## 3. Citation, Conflict & Abstention Rules
- Every factual claim in `qa_answers[]` must cite at least one entry in `citations[]` (`source_file`, `version_tag`, `sha256_prefix`, `locator`, `verbatim_excerpt`).
- Never silently merge `v1` and `v2` when `numeric_diffs` or `claim_diffs` exist; attribute each figure to its version and flag `version_conflict` unless `case.json` defines precedence.
- If `likely_unanswerable_in_kb` is confirmed after reading source files, set `answer_status: "insufficient_evidence_in_kb"` (or `"unreadable_or_restricted"` when blocked) with a specific `missing_evidence_note`.
- Never claim access to private Zotero libraries, remote publisher portals, or unprovided revisions.

## 4. Non-Deadlocking Validation Policy
- `validate_kb_qa_output.py` returns **exit 1 (`critical_errors[]`) ONLY** for: missing/invalid `result.json`, empty `result` or missing/empty dynamic `output_contract` path/field, `case_id` mismatch when `case.json` provides one, or unreplaced placeholder tokens.
- Citation grounding, inventory completeness, gap notes, and formatting checks emit advisory `warnings[]` with **exit 0** to prevent validation retry loops.
