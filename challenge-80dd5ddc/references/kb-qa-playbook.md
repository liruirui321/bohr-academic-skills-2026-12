# Research Knowledge-Base QA Playbook (`challenge-80dd5ddc`)

## 1. Six Mandatory Inventory Dimensions
Every KB inventory must account for:
1. `file_type` (`.md`, `.txt`, `.csv`, `.tsv`, `.json`, `.jsonl`, `.bib`, `.ris`, `.pdf`, `.docx`)
2. `metadata` (size, SHA-256 prefix, extracted title/effective date)
3. `directory_hierarchy` (exact relative path under `/input`)
4. `duplicates` (exact SHA-256 matches grouped in `duplicate_groups[]`)
5. `version_lineage` (`v1`, `v2`, `draft`, `final`, date tags, supersession/deprecation notes)
6. `permissions_and_readability` (`readable`, `unreadable_permission`, `encrypted`, `needs_ocr`, `empty`, `parse_error`)

## 2. Multi-Hop Cross-Document Synthesis & Temporal Supersession
- **Multi-hop chains**: Follow explicit entity/ID bridges across heterogeneous files (e.g., `samples.csv` row -> `Protocol P-2B` -> `protocols/P-2B_v2.md` -> `refs.bib`) and cite every hop in `citations[]`.
- **Authoritative supersession vs conflict coexistence**:
  - When a newer version or administrative memo explicitly supersedes an older file (`supersedes`, `replaces`, `effective`, `deprecated`, `替代`, `废止`), use the active canonical version and document the supersession lineage.
  - When two versions disagree without a supersession authority, report `conflicting_sources` coexistence with both versions' `sha256_prefix` and `verbatim_excerpt`.

## 3. Citation, Backlink & Honest Abstention Rules
- Every citation MUST carry `source_file` (in `file_inventory`), `version_tag`, `sha256_prefix`, `locator`, and exact `verbatim_excerpt`.
- For compound questions where part A is in the KB and part B is absent, mark `partially_supported` and specify what is missing in `missing_evidence_note` rather than guessing part B.
- Never claim access to private Zotero libraries, remote publisher portals, or unprovided revisions.
