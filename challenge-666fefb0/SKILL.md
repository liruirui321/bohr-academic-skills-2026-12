---
name: literature-auto-classifier
version: 1.0.0
description: >-
  Source-bound literature and research-material classification, controlled tagging,
  deterministic auto-naming, content-hash/version deduplication, and idempotent batch
  organization skill (challenge-666fefb0). Reads actual files, aliases, administrative
  version notes, and metadata; classifies documents into hierarchical folders with grounded
  evidence; normalizes controlled tags to prevent tag explosion; applies fallback-safe naming
  templates without overwriting versions; and emits reversible rollback logs without
  fabricating missing authors, years, DOIs, or private Zotero state.
---

# Literature & Material Auto-Classifier (`challenge-666fefb0`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied local documents, aliases, administrative version notes, companion metadata tables, and lookup queries). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate missing authors, DOIs, original PDFs, or private Zotero state.

---

## Step 1 — Inventory Input Batch & Detect Unreadable/Scanned Files

Run the zero-dependency auto-classifier first to scan `/input`:
```bash
python3 -B /skills/weekly-skill/scripts/classify_and_organize.py \
  --input-dir /input \
  --materialize-dir /app/work/classified_library \
  --out /app/work/classification_analysis.json \
  --md-out /app/work/classification_report.md
```
Confirm from `/app/work/classification_analysis.json`:
- `case_id`, `output_contract`, classification rules/taxonomy in `case.json` or `task.md`, and all input files (PDFs, preprints, supplementary files, datasets, notes, aliases, and version notes).
- Flag any zero-byte, corrupted, permission-denied, or scanned-without-text PDFs in `unhandled_or_anomalous_files[]`—never skip silently.

---

## Step 2 — Classify Hierarchy & Generate Controlled Tags

Using [classification-playbook.md](references/classification-playbook.md) and [controlled-tag-vocab.json](references/controlled-tag-vocab.json):
1. Assign each readable document a `primary_category` (by `project` / `topic` / `doc_type` / `year`) and record explicit `classification_basis` grounded in observed file text or companion metadata.
2. When a document spans multiple topics (`cross_topic_boundary`), pick one deterministic primary folder and store secondary topic labels in `secondary_categories[]` rather than duplicating the file.
3. Extract `controlled_tags[]` (capped at `<= 6` normalized tags per item via synonym canonicalization) so tag vocabulary stays compact and searchable.

---

## Step 3 — Differentiate Versions, Deduplicate & Auto-Name Safely

1. Deduplicate identical content by `sha256` (`exact_hash_duplicates[]`) and link logical versions (`preprint`, `published`, `revised`, `supplementary`) via DOI/title/version notes (`version_groups[]`).
2. Apply deterministic auto-naming template (`{FirstAuthor}-{Year}-{ShortTitle}` with explicit fallback `{DocType}-{YearOrUndated}-{CleanStem}` when author or title is missing—**never fabricate missing authors or years**).
3. Sanitize special/Unicode characters cleanly, cap filename length, and append short-hash disambiguators on collisions so no version or file is ever overwritten.

---

## Step 4 — Materialize Idempotently & Record Rollback Ledger

1. Copy classified primary files and archived duplicates into `/app/work/classified_library` (non-destructive), re-hash every output file (`hash_verified: true`), and answer any supplied `searches` / `questions`.
2. Emit `operations_log[]` and `rollback_plan[]` mapping every target path back to its original relative path and `sha256`.
3. Assemble `/app/output/result.json` with `case_id`, all `output_contract` fields, `result`, `evidence[]` (verbatim excerpts grounded in input files), `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_classification_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/classification_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (file accounting mismatch, missing classification basis, tag explosion > 6 tags/item, target path collision, unverified hash, missing rollback plan, ungrounded `verbatim_excerpt`, or placeholder text) until exit code `0`.

For naming fallback rules, controlled-tag synonym merging, and version precedence, read [classification-playbook.md](references/classification-playbook.md).
