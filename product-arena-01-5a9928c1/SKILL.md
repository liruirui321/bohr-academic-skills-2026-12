---
name: scientific-literature-translator
version: 1.0.0
description: >-
  Terminology-locked, paragraph-aligned scientific literature translation and
  verification skill (product-arena-01-5a9928c1, Reading 03). Extracts source
  segments with multi-column PDF/DOCX/text awareness, enforces a single global
  glossary across title/abstract/body/captions, preserves numbers, units,
  citations, equations, and negation qualifiers verbatim, and audits every
  bilingual pair deterministically.
---

# Scientific Literature Translation & Verification (Reading 03)

Follow this 5-step protocol for every translation case (`/input/case.json`, `/input/task.md`, source documents, and optional glossaries). Work under `/app/work`, deliver `/app/output/result.json` (plus any contract markdown/JSON files), and never drop paragraphs, alter numbers/negations, or fabricate unreadable segments.

---

## Step 1 — Inspect Input, Segment Source & Extract Protected Tokens

Run the zero-dependency workorder builder first:
```bash
python3 -B /skills/weekly-skill/scripts/prepare_translation_workorder.py \
  --input-dir /input \
  --out /app/work/translation_workorder.json \
  --md-out /app/work/translation_workorder.md
```
Inspect `/app/work/translation_workorder.json`:
- Confirm `case_id`, translation `direction` (`en->zh` or `zh->en`), `output_contract`, and any skipped sections specified in `task.md` (e.g., if `task.md` excludes bibliography).
- Review `segments[]` (`segment_id`, `page`, `section`, `block_type`, `source_text`) and `protected_tokens` (numbers, units, citations, figure/table IDs, equations, negation/qualifier cues).
- Note any `unreadable_pages` or OCR warnings—mark untranslatable/unreadable segments honestly rather than guessing.

---

## Step 2 — Lock the Global Terminology Table (`terminology_table`)

Before translating any body paragraph:
1. Load all supplied glossary entries (`terms.json`, `terms.csv`, `glossary.json`) into `terminology_table` with `"locked": true`.
2. Resolve any extracted candidate terms (`Acronym (Full Name)`, domain nouns) into consistent 1-to-1 translations and lock them globally.
3. Enforce **one source term -> one canonical translation** across the entire document (Title, Abstract, Headings, Body, Figure/Table Captions, Conclusions). Never translate the same technical term inconsistently across sections.

---

## Step 3 — Translate Segment-by-Segment with Context & Relational Fidelity

Translate every segment in `translation_workorder.json` in order while preserving 1-to-1 `segment_id` mapping:
- **Never skip, merge, or duplicate segments**; preserve `source_text` verbatim in each bilingual entry.
- **Numbers, Units & Equations**: Copy all numbers, ranges, p-values, units (`°C`, `μm`, `mg·L⁻¹`), and inline `$...$` / `(1)` equation markers without rounding or sign errors.
- **Citations & Cross-References**: Retain `[12]`, `(Author, 2024)`, `Fig. 1` / `图 1`, `Table 2` / `表 2` exact indices.
- **Negations, Qualifiers & Referents**: Preserve polarity (`not`, `without`, `non-significant`, `only if`, `unless`, `except`), causal/concessive logic (`although`, `whereas`), and exact referents; record `translation_notes` when disambiguating pronouns or complex clauses.

---

## Step 4 — Assemble `/app/output/result.json` & Bilingual Deliverable

Write `/app/output/result.json` (and any companion bilingual `.md` / `.json` required by `output_contract`) containing:
- `case_id`: exact match from `/input/case.json`.
- `status` (`"success"` | `"partial"` | `"unreadable"` | `"cannot_determine"` | `"failed"`) and `status_reason`.
- `result`:
  - `direction`: `"en->zh"` or `"zh->en"`.
  - `terminology_table`: locked `[{term_id, source_term, target_term, aliases, locked, source}]`.
  - `bilingual_segments`: 1-to-1 array `[{segment_id, page, section, block_type, source_text, translated_text, segment_status, translation_notes}]`.
  - `verification_checklist`: human-reviewable summary of numbers, negations, citations, and locked terms checked.
- `evidence`: provenance records linking translations back to `(source_document_id, page, segment_id, verbatim_excerpt)`.
- `uncertainties`: any unreadable/OCR-corrupted passages, ambiguous abbreviations, or untranslatable items requiring human confirmation.

---

## Step 5 — Run 10-Point Deterministic Fidelity & Terminology Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_translation_output.py \
  --case-json /input/case.json \
  --workorder-json /app/work/translation_workorder.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (dropped/duplicated `segment_id`, altered `source_text`, violated glossary lock, dropped number/citation/figure index, missing negation marker, wrong target language script, or placeholder text) until exit code `0`.

For detailed segmentation, glossary locking, and relational fidelity rules, read [translation-playbook.md](references/translation-playbook.md).
