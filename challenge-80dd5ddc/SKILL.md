---
name: research-kb-qa-verifier
version: 1.0.0
description: >-
  Source-bound research knowledge-base indexing and citation-grounded QA skill (challenge-80dd5ddc).
  Inventories multi-directory, multi-format local knowledge bases with SHA-256 hashes, permission/
  readability status, exact deduplication, and administrative version lineage; retrieves ranked
  evidence passages across files; binds every answer claim to exact file, version/hash, page/line
  locator, and verbatim excerpt; and enforces honest abstention when KB evidence is missing,
  conflicting, or restricted without fabricating external Zotero or publisher sources.
---

# Research Knowledge-Base QA & Provenance Verifier (`challenge-80dd5ddc`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and the local multi-file knowledge base). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate missing KB facts, private Zotero accounts, or unverified external sources.

---

## Step 1 — Inventory KB Files, Permissions, Hashes & Versions

Run the zero-dependency KB indexer and retriever first:
```bash
python3 -B /skills/weekly-skill/scripts/index_and_query_kb.py \
  --input-dir /input \
  --out /app/work/kb_index.json \
  --md-out /app/work/kb_report.md
```
Confirm from `/app/work/kb_index.json`:
- `case_id`, `output_contract`, and the exact questions/queries requested in `case.json` and `task.md`.
- Every file's `path`, `sha256_prefix`, `file_type`, `read_status` (`readable`, `unreadable_permission`, `needs_ocr`, `encrypted`, `empty`), `version_tag`, and `duplicate_group_id`.
- **Never treat unreadable or permission-restricted files as read**; never silently drop historical versions or aliases.

---

## Step 2 — Reconcile Duplicates, Aliases & Version Lineage

1. Group exact SHA-256 duplicates (`duplicate_groups[]`) and administrative version families (`version_families[]`, e.g., `v1`, `v2`, `draft`, `final`, `revised`).
2. When multiple versions of the same document disagree on numbers, dates, or claims:
   - Explicitly report both versions with their `sha256_prefix` and `version_tag`.
   - Flag `version_conflict` in `uncertainties[]` unless `case.json` defines an authoritative precedence rule.

---

## Step 3 — Retrieve Passages & Answer Questions with Sentence-Level Backlinks

For each question in `qa_answers[]`:
1. Inspect the ranked candidate snippets from `kb_index.json` and read the underlying source files directly.
2. Assign `answer_status` from [uncertainty-taxonomy.json](references/uncertainty-taxonomy.json):
   - `supported`
   - `partially_supported`
   - `conflicting_sources`
   - `insufficient_evidence_in_kb`
   - `unreadable_or_restricted`
3. Attach `citations[]` to every `supported` / `partially_supported` / `conflicting_sources` answer, specifying `source_file`, `version_tag`, `sha256_prefix`, `locator` (page/line/section), and `verbatim_excerpt` copied directly from the file.
4. **Strict Abstention**: If the KB contains no supporting passage for a question, set `answer_status: "insufficient_evidence_in_kb"`, state clearly what is missing in `missing_evidence_note`, and **do not guess or backfill from memory**.

---

## Step 4 — Assemble `/app/output/result.json`

Include `case_id`, `output_contract` fields, `result` (`file_inventory`, `duplicate_groups`, `version_families`, `qa_answers`), `evidence[]`, `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_kb_qa_output.py \
  --case-json /input/case.json \
  --index-json /app/work/kb_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (unaccounted KB files, missing hash/version on citation, ungrounded `verbatim_excerpt`, unsupported answer without `insufficient_evidence_in_kb`, fabricated external/Zotero claims, or placeholder text) until exit code `0`.

For chunking, version precedence, and abstention rules, read [kb-qa-playbook.md](references/kb-qa-playbook.md).
