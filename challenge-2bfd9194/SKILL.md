---
name: research-library-file-manager
version: 3.0.0
description: >-
  Non-destructive research library organization, SHA-256 exact deduplication, DOI/title
  near-duplicate matching, Author_Year_ShortTitle canonical naming, broken-link/sidecar/orphan
  auditing, and version-chain diffing skill (challenge-2bfd9194). Never mutates /input,
  never fabricates missing metadata or Zotero state, and emits only contract outputs.
---

# Research Library & File Manager (`challenge-2bfd9194`)

Follow this 5-step protocol for `/input/case.json`, `/input/task.md`, and local library files, aliases, version notes, companion catalogs, and lookup queries. Work under `/app/work`, keep `/input` 100% read-only, emit strictly `output_contract` files under `/app/output/` (default `result.json` only—never write unrequested `.tar.gz`/archives into `/app/output/`), and never invent missing metadata or private Zotero state.

---

## Step 1 — Inventory Files, Permissions & Health Without Silent Skipping

Run the zero-dependency library manager first:
```bash
python3 -B /skills/weekly-skill/scripts/manage_research_library.py \
  --input-dir /input \
  --materialize-dir /app/work/organized_library \
  --out /app/work/library_analysis.json \
  --md-out /app/work/library_report.md
```
Confirm from `/app/work/library_analysis.json`:
- `case_id`, `output_contract`, POSIX permissions, sizes, timestamps, and all files under `/input` (including deep paths and CJK/special-character filenames).
- Flag `empty_zero_byte`, `unreadable_permission`, `corrupt_file`, and `scanned_no_text_layer` in `skipped_or_anomalous_files[]` and `uncertainties[]`—never silently skip.

---

## Step 2 — Deduplicate by SHA-256, Match Near-Duplicates & Reconstruct Version Chains

- **Exact content deduplication**: Identical `sha256` -> `exact_hash_duplicates[]`; retain canonical clean path as `active_indexed` and archive duplicate copies to `_duplicates_archive/` without deleting originals.
- **Near-duplicate DOI/title matching**: Distinct-hash pairs with matching `doi` or normalized title similarity `>= 0.85` -> `near_duplicates[]` (`version_revision` vs `near_duplicate_content`).
- **Version chains**: Link drafts/preprints/revisions/finals via `doi`, `aliases`, `version_notes`, and version tokens with `transitions[]` (`bytes_delta`, `mtime_gap_days`, `text_diff_summary`). Never overwrite earlier versions.

---

## Step 3 — Taxonomy, Canonical Filename Plan & Provenance

- Classify `doc_type` (`paper`, `dataset_or_table`, `notes_and_docs`, `structured_metadata`, `code_or_script`, `other`) and `taxonomy_bucket` deterministically by rule.
- Generate `canonical_filename` (`Author_Year_ShortTitle.ext` when author+year+title are verified, else `Year_ShortTitle.ext` or sanitized original—never fabricate missing authors, years, or DOIs).
- Populate `metadata_provenance` (`{field: source_locator}`) for every non-null field; list missing fields explicitly in `missing_metadata_fields[]`.

---

## Step 4 — Audit Broken Links, Missing Sidecars & Orphan Files and Assemble `result.json`

- Review `audit_findings` (`broken_links[]`, `missing_catalog_targets[]`, `orphan_files[]`) and verify post-copy `sha256` parity under `/app/work/organized_library`.
- Keep cleanly organized/dedupable folders at `status: "success"` (including folders with exact duplicates archived or orphan files noted).
- Use `status: "partial"` ONLY when genuine missing, unreadable, corrupt, scanned-no-text, broken-link, or conflicting metadata files exist.
- Write `/app/output/result.json` with `case_id`, `status`, `status_reason`, `result` (`library_summary`, `file_manifest`, `exact_hash_duplicates`, `near_duplicates`, `version_chains`, `audit_findings`, `skipped_or_anomalous_files`, `operations_log`, `rollback_plan`, `query_answers`), grounded `evidence[]`, and `uncertainties[]`.

---

## Step 5 — Run Non-Deadlocking Deterministic Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_library_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/library_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any fatal error (accounting mismatch, target collision, SHA-256 mismatch, missing metadata provenance or rollback plan, ungrounded excerpt, placeholders) until exit code `0`. Warnings never deadlock exit status.

For naming rules and recovery procedures, see [library-management-playbook.md](references/library-management-playbook.md), [library-policy.json](references/library-policy.json), and [output-schema.json](references/output-schema.json).
