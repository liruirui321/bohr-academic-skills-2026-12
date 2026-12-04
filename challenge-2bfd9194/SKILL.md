---
name: research-library-file-manager
version: 1.0.0
description: >-
  Source-bound research library repair, content-hash deduplication, version-chain
  reconstruction, metadata provenance maintenance, and recoverable archive management skill
  (challenge-2bfd9194). Inventories local files, aliases, administrative version notes, and
  companion tables; computes SHA-256 checksums and detects unreadable/corrupted/scanned files
  without silent skipping; rebuilds non-destructive version chains and target directory trees
  with reversible rollback logs; and answers library lookup queries strictly from verified
  artifacts without fabricating Zotero state, PDFs, or metadata.
---

# Research Library & File Manager (`challenge-2bfd9194`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied local document library, aliases, administrative version notes, companion metadata tables, and lookup questions). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate private Zotero account state, original PDFs, or ungrounded metadata.

---

## Step 1 — Inventory Files, Permissions, Aliases & Version Notes

Run the zero-dependency library manager first to inventory `/input` and compute SHA-256 hashes:
```bash
python3 -B /skills/weekly-skill/scripts/manage_research_library.py \
  --input-dir /input \
  --materialize-dir /app/work/organized_library \
  --out /app/work/library_analysis.json \
  --md-out /app/work/library_report.md
```
Confirm from `/app/work/library_analysis.json`:
- `case_id`, `output_contract`, and all files under `/input` (including deep paths, Chinese/special-character filenames, PDFs, companion CSV/JSON metadata, and administrative version notes).
- File health flags: `ok`, `empty_zero_byte`, `unreadable_permission`, `corrupt_json_or_archive`, `scanned_or_no_text_layer`. **Never silently skip anomalous files.**

---

## Step 2 — Deduplicate by Content Hash & Reconstruct Version Chains

1. **Deduplicate by `sha256`, never by filename alone**:
   - Identical `sha256` across different paths/aliases -> group as exact content duplicates (`exact_hash_duplicates[]`), keep one canonical primary copy and archive secondary aliases without deleting or overwriting originals.
2. **Reconstruct logical version chains**:
   - Combine administrative version notes, alias tables, filename version tokens (`v1`/`v2`/`draft`/`revised`/`final`/`preprint`/`published`/`SI`), DOI/title matches, and `mtime` to link `version_chains[]` (`supersedes`, `superseded_by`, `active_version`, `archived_versions`).
   - Never overwrite an earlier version with a later one using the same filename.

---

## Step 3 — Extract Metadata with Field-Level Provenance

1. Extract metadata (`title`, `authors`, `year`, `doi`, `doc_type`, `project`, `instrument_or_dataset`) only from verified sources:
   - Companion metadata tables, `case.json` manifests, administrative notes, PDF text (`pdftotext`), or explicit filename segments.
2. Record `metadata_provenance` (`{field: source_locator}`) for every populated field.
3. Leave unverifiable fields explicitly `null` / `"missing"` and log them in `missing_metadata_fields[]`—**never guess authors, years, or DOIs from vague labels**.

---

## Step 4 — Execute Non-Destructive Organization, Recovery & Rollback Logs

1. Materialize the target directory tree under `/app/work/organized_library` (or `/app/output/library` if required by `output_contract`) using sanitized collision-free paths.
2. Re-hash every materialized target file to verify `source_sha256 == target_sha256`.
3. Produce complete `operations_log[]`, `rollback_plan[]`, and `query_answers[]` (answering any library search/lookup questions in `case.json` purely from indexed files).
4. Assemble `/app/output/result.json` with `case_id`, all `output_contract` fields, `result`, `evidence[]` (verbatim excerpts grounded in input files), `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_library_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/library_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (file accounting mismatch, target path collision, missing SHA-256 verification, missing metadata provenance, missing rollback plan, ungrounded `verbatim_excerpt`, or placeholder text) until exit code `0`.

For naming templates, permission/hash rules, and recovery workflows, read [library-management-playbook.md](references/library-management-playbook.md).
