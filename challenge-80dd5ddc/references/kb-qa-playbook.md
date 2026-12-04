# Research Knowledge-Base QA Playbook (`challenge-80dd5ddc`)

## 1. Six Mandatory Inventory Dimensions
Every KB inventory must account for:
1. `file_type` (`.md`, `.txt`, `.json`, `.csv`, `.pdf`, etc.)
2. `metadata` (size, SHA-256 prefix, extracted title/date if available)
3. `directory_hierarchy` (exact relative path under `/input`)
4. `duplicates` (exact SHA-256 matches grouped cleanly)
5. `version_lineage` (`v1`, `v2`, `draft`, `final`, date suffixes, administrative notes)
6. `permissions_and_readability` (`readable`, `unreadable_permission`, `encrypted`, `needs_ocr`, `empty`)

## 2. Citation & Backlink Contract
- Every factual claim in `qa_answers[]` must cite at least one entry in `citations[]` with:
  - `source_file` (must exist in `file_inventory`)
  - `version_tag` and `sha256_prefix`
  - `locator` (`page=N`, `line=A-B`, `section=...`, or JSON path)
  - `verbatim_excerpt` (exact substring from the cited source)
- Never merge claims from `v1` and `v2` without noting which version states which fact.

## 3. Honest Abstention & Boundary Rules
- If a question cannot be answered from readable KB files, `answer_status` must be `insufficient_evidence_in_kb` or `unreadable_or_restricted`, with a concrete `missing_evidence_note`.
- Never claim access to private Zotero libraries, remote publisher portals, or unprovided revisions.
