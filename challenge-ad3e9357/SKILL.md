---
name: patent-technical-literature-search
version: 1.0.0
description: >-
  Source-bound patent and technical literature search skill (challenge-ad3e9357).
  Normalizes patent identifiers (application, publication, grant, priority) with kind codes,
  separates observed family links from exhaustive families and equal claim scope, enforces
  honest unknown current official legal status when live registry records are absent,
  retains USPTO facsimile and WO merged OCR boundaries, maps source-located claim versions,
  tracks Green/Yellow/Red authorization tiers, and blocks FTO or infringement advice.
---

# Patent & Technical Literature Search (`challenge-ad3e9357`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, patent records, USPTO/WO PDF facsimiles, and scientific comparison papers). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate legal status, exhaustive families, or legal/FTO opinions.

---

## Step 1 — Inventory Sources, Authorization Tiers & Patent Corpus

Run the zero-dependency patent corpus inspector first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_patent_corpus.py \
  --input-dir /input \
  --out /app/work/patent_corpus_index.json \
  --md-out /app/work/patent_corpus_summary.md
```
Confirm from `/app/work/patent_corpus_index.json`:
- `case_id`, `output_contract`, distinct number/topic queries, and available patent vs. scientific literature files.
- Source authorization tiering (`green` = open/authorized local corpus, `yellow` = metadata-only/limited display, `red` = paywalled/restricted — never scrape, bypass paywalls, or expose restricted full text).
- Any USPTO facsimile or WO merged PDF pages flagged `needs_ocr: true` or `ocr_boundary_retained`.

---

## Step 2 — Normalize Patent Numbers & Separate Date/Role Semantics

Using [patent-number-rules.json](references/patent-number-rules.json):
- Parse each patent number into `{country_code, serial, kind_code, number_role, canonical_id}`.
- Explicitly distinguish `application_number`, `publication_number` (e.g., `US...A1`, `WO...A1`, `EP...A1`, `CN...A`), `grant_number` (e.g., `US...B2`, `EP...B1`, `CN...B`), and `priority_number`.
- **Never conflate priority date with filing date**, and never treat a publication number (`A1`) as proof of grant (`B2`).

---

## Step 3 — Bound Patent Families & Audit Legal Status Honestly

1. **Family Boundary**: Separate `observed_links` (priority/continuation/citation links found in `/input`) from exhaustive simple/extended families. Unless an authorized full family registry is supplied, explicitly set:
   - `is_exhaustive_family: false`
   - `equal_claim_scope_assumed: false`
   - Never merge distinct patents that merely share keywords into one family.
2. **Legal Status**: Record `status_source`, `source_tier`, `observed_status`, `observed_date`, and `query_date` (and lag note). If no live official registry response dated for the current query is present, set `current_official_legal_status: "unknown"`—**never extrapolate "active/in-force" from old facsimiles or secondary reposts**.

---

## Step 4 — Extract Source-Located Claims, Technical Literature & Risk Grades

1. **Claim Versions**: Anchor every claim summary to `patent_id`, `claim_version` (`application` | `granted` | `amended` | `unverified_ocr`), `source_document_id`, `page`, and `verbatim_excerpt`. Retain WO merged OCR / low-text boundaries in `uncertainties[]` without guessing missing text.
2. **Topic & Technical Literature**: Construct transparent queries combining keywords, IPC/CPC classes, assignees, and citations; keep patent results and scientific comparison papers distinctly typed.
3. **No Legal/FTO Advice**: Never output infringement conclusions, freedom-to-operate (FTO) clearance, or validity verdicts.
4. Assemble `/app/output/result.json` with `case_id`, `output_contract` fields, `result`, `evidence[]`, `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_patent_output.py \
  --case-json /input/case.json \
  --corpus-index /app/work/patent_corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (conflated number roles, fabricated `current_official_legal_status`, ungrounded claim version, false exhaustive-family/equal-scope claim, FTO/infringement wording, unflagged OCR boundary, or placeholder text) until exit code `0`.

For number grammar, family rules, and Green/Yellow/Red degradation policies, read [patent-search-playbook.md](references/patent-search-playbook.md).
