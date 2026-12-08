---
name: research-kb-qa-verifier
version: 1.1.0
description: >-
  Source-bound multi-format research KB indexing and grounded QA skill
  (challenge-80dd5ddc). Inventories Markdown, TXT, CSV/TSV, JSON/JSONL,
  BibTeX/RIS, DOCX, and PDFs with SHA-256 hashes and readability status;
  runs bilingual CN/EN bigram BM25 and multi-hop cross-document retrieval;
  resolves temporal supersession vs unresolved conflicts; and enforces strict
  out-of-KB abstention without fabricating external Zotero or publisher sources.
---

# Research Knowledge-Base QA & Provenance Verifier (`challenge-80dd5ddc`)

Follow this 5-step protocol on `/input/case.json`, `/input/task.md`, and the local knowledge base. Work under `/app/work`, write final outputs to `/app/output` (`result.json` with `case_id` and all `output_contract` fields), and never fabricate missing KB facts or private Zotero/publisher sources.

## Step 1 — Multi-Format KB Inventory, Permissions & Retrieval

Run the indexer and bilingual/multi-hop retriever first:
```bash
python3 -B /skills/weekly-skill/scripts/index_and_query_kb.py \
  --input-dir /input \
  --out /app/work/kb_index.json \
  --md-out /app/work/kb_report.md
```
Inspect `/app/work/kb_index.json`:
- Verify `case_id`, `output_contract`, and all `questions[]` from `case.json`/`task.md`.
- Confirm multi-format coverage across Markdown, TXT, CSV/TSV (row-level locators), JSON/JSONL, BibTeX/RIS, DOCX, and PDF (`fitz`/`pdftotext` fallback).
- Check every file's `path`, `sha256_prefix`, `file_type`, `read_status` (`readable`, `unreadable_permission`, `needs_ocr`, `encrypted`, `empty`, `parse_error`), `version_tag`, and `family_key`.
- **Never treat unreadable/needs_ocr/encrypted files as read**; never silently drop duplicates or older versions.

## Step 2 — Deduplication, Temporal Supersession & Conflict Lineage

1. Group exact SHA-256 duplicates (`duplicate_groups[]`) and document version families (`version_families[]`).
2. Distinguish **two version states**:
   - **Authoritative supersession** (`authoritative_supersession`): when an explicit administrative note, effective date, published erratum/corrigendum over an older preprint, or status (`supersedes`, `replaces`, `deprecated`, `erratum`, `替代`, `废止`, `更正`) marks a canonical newer version over `v1`/preprint (never an unapproved `draft`), answer from the canonical version and cite the supersession lineage.
   - **Unresolved conflict** (`unresolved_conflict`): when versions or distinct active files disagree on values, units, signs, or polarity without supersession sign-off, set `answer_status: "conflicting_sources"`, cite **all** conflicting sources with `sha256_prefix` and `verbatim_excerpt`, and record `version_conflict` in `uncertainties[]`.

## Step 3 — Multi-Hop Synthesis, Bilingual Grounding & Strict Abstention

For each question in `qa_answers[]`:
1. Inspect `top_passages` and `multi_hop_chains` in `kb_index.json`, and read raw files directly when synthesizing cross-document bridges (e.g., sample CSV -> protocol Markdown -> BibTeX/RIS record) across CN/EN equivalents.
2. Preserve exact numerical, unit, and polarity constraints; never falsely abstain (`insufficient_evidence_in_kb`/`cannot_determine`) when multi-doc or bilingual evidence answers the question.
3. Assign `answer_status` from [uncertainty-taxonomy.json](references/uncertainty-taxonomy.json):
   - `supported` (all sub-claims grounded; includes cleanly superseded canonical/erratum versions)
   - `partially_supported` (some sub-claims grounded, others missing—list `missing_evidence_note`)
   - `conflicting_sources` (unresolved numerical/unit/polarity disagreement across versions or files)
   - `insufficient_evidence_in_kb` (out-of-KB or zero grounded attribute support—never backfill from prior weights)
   - `unreadable_or_restricted` (evidence gated behind `needs_ocr`/`encrypted`/`unreadable_permission`)
4. Every `citations[]` entry MUST specify `source_file`, `version_tag`, `sha256_prefix`, `locator`, and exact `verbatim_excerpt` present in the local readable file.

## Step 4 — Assemble `/app/output/result.json`

Include `case_id`, all `output_contract` fields, `result` (`file_inventory`, `duplicate_groups`, `version_families`, `qa_answers`), `evidence[]`, `status` (`"success"` whenever all questions are cleanly resolvable; `"partial"` only when any item is insufficient/conflicting/unreadable), `status_reason`, and `uncertainties[]`.
Ensure `evidence[]` covers primary supporting documents and `uncertainties[]` records every missing-evidence, version-conflict, or unreadable-file boundary explicitly.

## Step 5 — Run Deterministic Output Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_kb_qa_output.py \
  --case-json /input/case.json \
  --index-json /app/work/kb_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit until exit code `0`. See [kb-qa-playbook.md](references/kb-qa-playbook.md), [output-schema.json](references/output-schema.json), and [config-schema.json](references/config-schema.json).
