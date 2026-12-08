---
name: research-library-file-manager
version: 3.1.0
description: >-
  Non-destructive research library organization, SHA-256 exact deduplication, DOI/title
  near-duplicate matching, Author_Year_ShortTitle canonical naming, broken-link/sidecar/orphan
  auditing, and version-chain diffing skill (challenge-2bfd9194). Never mutates inputs,
  never fabricates missing metadata or Zotero state, and emits only contract outputs.
---

# Research Library & File Manager (`challenge-2bfd9194`)

Follow this 5-step protocol for local library files, `case.json`, `task.md`, aliases, version notes, companion catalogs, and lookup queries. Both scripts auto-discover `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]` (skipping empty or dotfile-only implicit directories). Work under `/app/work`, keep inputs 100% read-only, emit strictly `output_contract` files under `/app/output/` (`result.json` only unless specified), and never invent missing metadata or Zotero state.

---

## Step 1 — Inventory Files, Permissions & Health Without Silent Skipping

Run the zero-dependency library manager (omit `--input-dir` / `--case-json` to auto-discover):
```bash
python3 -B /skills/weekly-skill/scripts/manage_research_library.py \
  --materialize-dir /app/work/organized_library \
  --out /app/work/library_analysis.json \
  --md-out /app/work/library_report.md
```
Confirm from `/app/work/library_analysis.json`:
- `case_id`, `output_contract`, POSIX permissions, sizes, timestamps, and all files (including deep paths and CJK/special-character filenames).
- Flag `empty_zero_byte`, `unreadable_permission`, `corrupt_file`, and `scanned_no_text_layer` in `skipped_or_anomalous_files[]` and `uncertainties[]`—never silently skip.

---

## Step 2 — Deduplicate by SHA-256, Match Near-Duplicates & Reconstruct Version Chains

- **Exact content deduplication**: Identical `sha256` -> `exact_hash_duplicates[]`; retain clean canonical path as `active_indexed` and archive duplicates to `_duplicates_archive/` without deleting originals.
- **Near-duplicate DOI/title matching**: Distinct-hash pairs with matching `doi` or normalized title similarity `>= 0.85` -> `near_duplicates[]` (`version_revision` vs `near_duplicate_content`).
- **Version chains**: Link drafts/preprints/revisions/finals via `doi`, `aliases`, `version_notes`, and version tokens (`v1->v2->final`) with `transitions[]` (`bytes_delta`, `mtime_gap_days`, `text_diff_summary`).

---

## Step 3 — Taxonomy, Canonical Filename Plan & Provenance

- Classify `doc_type` (`paper`, `dataset_or_table`, `notes_and_docs`, `structured_metadata`, `code_or_script`, `other`) and `taxonomy_bucket` deterministically by rule.
- Generate `canonical_filename` (`Author_Year_ShortTitle.ext` when verified, else `Year_ShortTitle.ext` or `sanitized_original_no_fabrication`—never fabricate authors, years, or DOIs).
- Populate `metadata_provenance` (`{field: source_locator}`) for every non-null field; list missing fields explicitly in `missing_metadata_fields[]`.

---

## Step 4 — Audit Links, Sidecars & Orphans and Assemble `result.json`

- Review `audit_findings` (`broken_links[]`, `missing_catalog_targets[]`, `orphan_files[]`) and verify post-copy `sha256` parity under `/app/work/organized_library`.
- Cleanly organized/dedupable libraries MUST emit `status: "success"` and `uncertainties: []` (including when exact duplicates or orphan files are noted).
- Use `status: "partial"` ONLY when genuine missing, unreadable, corrupt, scanned-no-text, broken-link, or conflicting metadata issues exist.
- Emit symmetric top-level keys (`case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`) in `/app/output/result.json` (never copy `output_contract` path keys or write unrequested sidecars).

---

## Step 5 — Run Non-Deadlocking Deterministic Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_library_output.py \
  --analysis-json /app/work/library_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any fatal error (key purity, unrequested sidecars, accounting mismatch, target collision, SHA-256 mismatch, missing provenance or rollback plan, ungrounded excerpt, placeholders) until exit `0`.

References: [library-management-playbook.md](references/library-management-playbook.md) · [library-policy.json](references/library-policy.json) · [output-schema.json](references/output-schema.json).
