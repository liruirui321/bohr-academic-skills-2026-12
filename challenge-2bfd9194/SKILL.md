---
name: research-library-file-manager
version: 3.0.0
description: >-
  Source-bound research library repair, content-hash deduplication, version-chain
  diffing, metadata reconciliation, and recoverable archive management skill
  (challenge-2bfd9194). Inventories local files, permissions, aliases, version notes, and
  companion tables; computes SHA-256 checksums without silent skipping; reconciles companion
  vs file metadata conflicts; builds non-destructive version chains with diff transitions and
  MANIFEST.sha256/.tar.gz verification without fabricating Zotero state or metadata.
---

# Research Library & File Manager (`challenge-2bfd9194`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and local documents, aliases, version notes, companion metadata tables, and lookup queries). Work under `/app/work`, write final deliverables to `/app/output` (`result.json` + all `output_contract` fields), and never fabricate private Zotero sync or ungrounded metadata.

---

## Step 1 — Inventory Files, Permissions, Aliases & Version Notes

Run the zero-dependency library manager first to inventory `/input`, snapshot permissions, and compute SHA-256 hashes:
```bash
python3 -B /skills/weekly-skill/scripts/manage_research_library.py \
  --input-dir /input \
  --materialize-dir /app/work/organized_library \
  --bundle-dir /app/output \
  --out /app/work/library_analysis.json \
  --md-out /app/work/library_report.md
```
Confirm from `/app/work/library_analysis.json` and `permission_snapshot.json`:
- `case_id`, `output_contract`, POSIX `mode`/`size_bytes`/`mtime_iso`, deep paths, and special-character filenames.
- File health flags: `ok`, `empty_zero_byte`, `unreadable_permission`, `corrupt_file`, `scanned_no_text_layer`. **Never silently skip anomalous files.**

---

## Step 2 — Deduplicate by Hash & Reconstruct Version-Chain Diffs

1. **Deduplicate by `sha256`, never by filename alone**: Identical `sha256` -> `exact_hash_duplicates[]`; retain canonical clean path as `active_indexed` and archive copies to `_duplicates_archive/`.
2. **Reconstruct chronological `version_chains[]` (excluding companion catalogs)**: Link preprints/drafts/revisions via DOI, `aliases`, version tokens, and `mtime`; record `transitions[]` (`bytes_delta`, `mtime_gap_days`, `text_diff_summary`). Never overwrite earlier versions.

---

## Step 3 — Reconcile Companion vs File Metadata with Provenance

1. Extract text from PDFs (`pdftotext` with `fitz`/PyMuPDF fallback), Markdown, CSV/TSV, JSON, BIB, RIS, and XML.
2. Reconcile companion CSV/JSON metadata against filename/text cues in `metadata_reconciliation[]`; escalate mismatches (`conflict=true`) to `uncertainties[]` and set `status="partial"`.
3. Record `metadata_provenance` (`{field: source_locator}`) for every populated field; leave missing fields `null`.

---

## Step 4 — Execute Non-Destructive Organization, Bundle & Recovery Logs

1. Materialize sanitized collision-free copies into `/app/work/organized_library` (or `/app/output/library`), verify `source_sha256 == target_sha256`, and emit `MANIFEST.sha256`, `permission_snapshot.json`, and `library_bundle.tar.gz`.
2. Produce complete `operations_log[]`, `rollback_plan[]`, `query_answers[]`, and `/app/output/result.json` with grounded verbatim `evidence[]`.

---

## Step 5 — Run Deterministic Archive & Parity Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_library_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/library_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (accounting mismatch, target collision, 10% spot re-hash mismatch, `.tar.gz` member mismatch, unescalated metadata conflicts, missing provenance/rollback, ungrounded `verbatim_excerpt`, or placeholders) until exit `0`.

For naming templates, permission/hash rules, and recovery workflows, read [library-management-playbook.md](references/library-management-playbook.md).
