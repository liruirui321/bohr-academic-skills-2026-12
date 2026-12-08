---
name: patent-technical-literature-search
version: 3.0.0
description: >-
  Source-bound patent & technical literature search skill (challenge-ad3e9357).
  Normalizes patent IDs and IPC/CPC classes, collapses priority/jurisdiction
  families, normalizes assignee aliases, separates claim scope from NPL papers,
  preserves offline legal-status & OCR boundaries, blocks FTO verdicts, and
  writes /app/output/result.json cleanly.
---

# Patent & Technical Literature Search (`challenge-ad3e9357`)

Execute this 4-step workflow across `/input/case.json`, `/input/task.md`, USPTO/WO PDF facsimiles, and patent/NPL files (JSON/CSV/TSV/BibTeX/RIS). Work in `/app/work`, write `/app/output/result.json` (plus only explicit `output_contract` paths—zero unrequested sidecars), and **never** fabricate live legal status, exhaustive families, or FTO/infringement verdicts.

## Step 1 — Inspect Corpus, IDs, IPC/CPC & Assignees
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_patent_corpus.py \
  --input-dir /input \
  --out /app/work/patent_corpus_index.json \
  --md-out /app/work/patent_corpus_summary.md
```
Inspect `/app/work/patent_corpus_index.json`:
- `normalized_patents[]`: separates `application`, `publication` (`A/A1/A2/U1`), `grant` (`B1/B2/C1/U`), and `priority` (`role_conflict`).
- `normalized_ipc_cpc[]` & `topic_query_expansion`: maps canonical IPC/CPC (`H01M50/403`) + hierarchy labels and builds separate `patent_boolean_query` vs `npl_boolean_query`.
- `observed_family_groups[]` & `normalized_assignees[]`: collapses shared priority/application/INPADOC links with `jurisdictions[]` and `earliest_priority_date` (`is_exhaustive_family: false`, `equal_claim_scope_assumed: false`), and normalizes assignee aliases.

## Step 2 — Separate Claims vs NPL, Legal Status & Whitespace
Consult [patent-search-playbook.md](references/patent-search-playbook.md) and [patent-number-rules.json](references/patent-number-rules.json):
- **Legal Status & Window**: Without a live official registry check for `query_date`, keep `current_official_legal_status: "unknown"`; log `observed_historical_status`, `observed_date`, `priority_date`, `filing_date`, and `nominal_20yr_window_end` with `expiration_basis`.
- **Claims vs NPL**: Anchor `claims_analysis[]` (`independent`/`dependent`) to `(source_document_id, page, claim_version)`. Keep `technical_literature[]` (`non_patent_literature`) separate—NPL gives benchmarks/prior art, never patent exclusivity.
- **Whitespace & Tiers**: Summarize `whitespace_and_omission_analysis` (NPL topics lacking patent hits, missing jurisdictions, `ocr_blind_spots`). Enforce `green` (open/verbatim), `yellow` (summary only), `red` (query templates only; never scrape/bypass).

## Step 3 — Write `/app/output/result.json` Directly
Include `case_id`, all `output_contract` fields, `status`, `status_reason`, `result` (`normalized_patents`, `normalized_ipc_cpc`, `normalized_assignees`, `family_analysis`, `legal_status_records`, `claims_analysis`, `technical_literature`, `topic_query_expansion`, `whitespace_and_omission_analysis`, `authorization_boundaries`), `evidence[]`, and `uncertainties[]`.

| Condition | Required `status` | Guardrail |
| --- | --- | --- |
| Readable corpus/PDFs, zero OCR/conflict/red gaps | `"success"` | Offline `unknown` live status alone does NOT force `partial` |
| OCR-failed pages, conflicts, red-tier, missing files | `"partial"` | Log exact gap in `uncertainties[]`; never guess OCR text |
| Zero patent records, NPL papers, and PDFs | `"cannot_determine"` | Never fabricate patent numbers or claims |

## Domain Red-Flags (Strictly Forbidden)
- **No Pub/Grant Conflation**: Never label `US...A1`/`WO...A1` as `grant`, or `US...B2`/`EP...B1` as `publication`.
- **No Overclaimed Families/Scope**: Keep `is_exhaustive_family: false` and `equal_claim_scope_assumed: false`.
- **No FTO / Infringement / Validity Verdicts**: Objective claim-to-corpus comparison only—never legal clearance.
- **No Priority/Filing Confusion**: Separate `priority_date` from `filing_date`; `filing_year + 20` is nominal only.
- **No Unrequested Sidecars**: Only `/app/output/result.json` plus explicit `output_contract` paths belong in `/app/output/`.

## Step 4 — Run Non-Deadlocking Diagnostic Validator
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_patent_output.py \
  --case-json /input/case.json \
  --corpus-index /app/work/patent_corpus_index.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```
- `exit 1` (`critical_errors`): missing/invalid `result.json`, empty `result`, `case_id` mismatch, missing contract file, or `TODO`/`TBD` placeholders.
- `exit 0` (`warnings`): pub/grant conflation, `is_exhaustive_family=true`, `equal_claim_scope_assumed=true`, fabricated live status, FTO wording, or ungrounded excerpt. Resolve real warnings once without looping.

## References
- Rules: [patent-number-rules.json](references/patent-number-rules.json)
- Playbook: [patent-search-playbook.md](references/patent-search-playbook.md)
- Schema & Example: [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
