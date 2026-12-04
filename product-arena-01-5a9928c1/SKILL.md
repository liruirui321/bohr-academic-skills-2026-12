---
name: scientific-literature-translator
version: 2.0.0
description: >-
  Terminology-locked, paragraph-aligned scientific literature translation &
  bilingual fidelity auditor skill (product-arena-01-5a9928c1, Reading 03).
  Auto-segments PDF, JATS XML, material.json, DOCX, and Markdown inputs,
  locks canonical terminology globally, checks dropped clauses, reversed
  comparisons, numbers/units, citations, and equations in one fast call, and
  validates /app/output/result.json without retry deadlocks.
---

# Scientific Literature Translation & Auditor (V2 / 文献翻译)

Use this **4-step workflow** to produce terminology-stable, paragraph-aligned scientific translations with verifiable source provenance and zero dropped clauses or reversed comparisons.

**Core Rules / 核心红线:**
1. **Final Output Path**: Always write `/app/output/result.json` (plus any files required by `case.json`'s `output_contract`). Preserve `case_id` verbatim when `case.json` is present.
2. **Honor Live `output_contract`**: Inspect `output_contract` in `case.json` first. When it specifies `status: "answered|partial|insufficient_evidence|input_error"` and `claims` (`kind`, `evidence`, `source_id`, `location`), use those exact keys and enum values; otherwise use `answered`/`partial` and include `claims` + `evidence` cleanly.
3. **Never Alter Facts or Fabricate / 严禁漏译与篡改**: Never drop clauses, merge/skip segments, round numbers, change units (`°C`, `μm`, `mg/g`), flip negations (`not`, `without`, `unless`), reverse comparisons (`>` vs `<`, `higher` vs `lower`), or guess unreadable/OCR-missing text.

---

## Step 1 — Auto-Discover Inputs & Build Translation Workorder (自动建单与术语锁定)

Run the multi-format workorder builder (supports PDF, `material.json`, JATS XML, DOCX, MD/TXT, and optional glossaries; auto-discovers `/input`, `/app/input`, `./input`, or `cwd` with or without `case.json`):

```bash
python3 -B /skills/weekly-skill/scripts/prepare_translation_workorder.py \
  --out /app/work/translation_workorder.json \
  --md-out /app/work/translation_workorder.md
```
*(Outside `/app`, omit `--out`/`--md-out` or pass `--input-dir input --out work/translation_workorder.json`.)*

Inspect `/app/work/translation_workorder.json`:
- Confirm `case_id`, `direction` (`en->zh` or `zh->en`), `output_contract`, and any scope exclusions in `task.md`.
- Review `glossary[]` (pre-locked terms) and `candidate_acronyms[]` (`Full Name (ABBR)`). Resolve every technical term into a **1-to-1 `terminology_table`** (`source_term -> target_term`, `locked: true`) BEFORE translating body text.
- Note any `unreadable_pages`—flag untranslatable passages honestly in `uncertainties`.

---

## Step 2 — Translate Segment-by-Segment with Fidelity Locks (逐段对照翻译与关系保真)

Translate every segment in `segments[]` in reading order, preserving exact `segment_id` and verbatim `source_text`:
1. **Terminology Consistency (术语稳)**: Use the exact locked `target_term` across Title, Abstract, Headings, Body, Figure/Table Captions, and Conclusions.
2. **Numbers, Units, Citations & Equations (数值与标记准)**: Keep every number, p-value, percentage, unit (`°C`, `μm`, `mg/g`), citation (`[12]`, `(Author, 2024)`), figure/table ref (`Fig. 1`/`图 1`, `Table 2`/`表 2`), and inline `$...$` formula intact.
3. **Clauses, Polarity & Register (句法与逻辑准)**:
   - Translate multi-clause sentences completely (never summarize 3 sentences into 1 short phrase).
   - Preserve comparison direction (`higher`/`greater` vs `lower`/`less`, `p < 0.05` vs `p > 0.05`) and polarity (`not`, `without`, `neither`, `only if`, `unless`).
   - Maintain formal academic register (`学术书面语`), adding `translation_notes` where pronouns or nested clauses require disambiguation.

Write `/app/output/result.json` containing:
- `case_id`: exact value from `case.json` (or `""` if absent).
- `status`: `"answered"` | `"partial"` | `"insufficient_evidence"` | `"input_error"` (or `"success"` if requested by contract).
- `status_reason`: concise summary of coverage and any unreadable segments.
- `result`: `direction`, `terminology_table`, `bilingual_segments` (1-to-1 `segment_id`, `source_text`, `translated_text`, `translation_notes`), and `answers` if `task.md` asks specific questions.
- `claims` (and/or `evidence`): source-bound provenance (`kind`, `evidence`, `source_id`, `location`).
- `uncertainties`: unreadable pages, ambiguous abbreviations, or unconfirmed items.

---

## Step 3 — Run Fast 1-Call Bilingual Quality Auditor (一键双语质检)

Run the deterministic bilingual auditor (`<0.5s`, zero network/LLM timeout risk) on `/app/output/result.json`:

```bash
python3 -B /skills/weekly-skill/scripts/audit_bilingual_draft.py \
  --result-json /app/output/result.json \
  --workorder-json /app/work/translation_workorder.json \
  --out /app/work/audit_report.json
```
Review `issues[]`:
- `terminology_drift` / `terminology_conflict`: unify inconsistent term translations across sections.
- `missing_number` / `unit_mismatch` / `dropped_citation` / `altered_equation`: restore missing numbers, units, refs, or inline LaTeX.
- `potential_dropped_clause` / `reversed_comparison` / `negation_flip_risk`: restore omitted clauses or flipped polarity immediately.
- `register_mismatch`: replace informal filler with academic prose.

Patch any genuine issues in `/app/output/result.json` once.

### Edge-Case & Failure-Mode Playbook (常见失败模式与边界处理)
- **Structured JSON (`material.json`) & JATS XML**: The V2 workorder builder extracts individual `paragraphs`/`sections`/`blocks`/`article-title` segments rather than stringifying raw JSON blobs.
- **No `case.json` Mode**: Runs cleanly even without `case.json`; align output structure to `task.md` and write `/app/output/result.json`.
- **Scanned / Unreadable Pages**: Never invent translations for `unreadable_pages`; mark `segment_status: "untranslatable"` and list exact pages in `uncertainties`.
- **Long Multi-Page Documents**: Carry forward the locked `terminology_table` and preceding referent context across chunks without altering `segment_id` alignment.
- **Mixed Languages / Untranslated Citations**: Keep author names, DOIs, chemical formulas, and equation labels exact inside `translated_text` while translating surrounding prose.

---

## Step 4 — Run Zero-Deadlock Validation (运行防死锁验收)

```bash
python3 -B /skills/weekly-skill/scripts/validate_translation_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

| Exit / Output | Meaning | Action |
| --- | --- | --- |
| `exit 1` | Missing/invalid `result.json`, empty deliverable, wrong `case_id`, or unreplaced placeholders (`TODO`/`TBD`/`placeholder`) | Fix the fatal error immediately and re-run once |
| `exit 0` + `warnings` | Advisory diagnostics from `audit_bilingual_draft` and schema checks | Review warnings once; fix real defects and finish cleanly (zero retry loops) |

For detailed segmentation and fidelity rules, see [translation-playbook.md](references/translation-playbook.md) and [output-schema.json](references/output-schema.json).
