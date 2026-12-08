---
name: scientific-literature-translator
version: 2.1.0
description: >-
  Terminology-locked, paragraph-aligned scientific literature translation &
  bilingual fidelity auditor skill (product-arena-01-5a9928c1). Segments PDF,
  JATS XML, material.json, DOCX, and Markdown; enforces global EN<->ZH glossary
  consistency, 100% parity for numbers/units/%/±/p-values/formulas/citations,
  and strict epistemic hedge/negation fidelity without validator deadlocks.
---

# Scientific Literature Translation (`product-arena-01-5a9928c1`)

Produce **terminology-stable, paragraph-aligned scientific translations** with verifiable source provenance, natural academic register, and zero dropped clauses, reversed comparisons, or polarity flips.

## Core Rules
1. **Final Output**: Write `/app/output/result.json` (plus any path required by `case.json`'s `output_contract`), preserving `case_id` verbatim and emitting zero unrequested sidecars.
2. **Honor `output_contract`**: Default clean status is `"success"` (`"partial"` only on missing glossary/unreadable gaps); honor `"answered"` ONLY when `case.json` specifies `"answered"` without `"success"`. Include `claims` + `evidence`.
3. **Zero Fabrication or Distortion**: Never drop clauses, merge/skip segments, alter numbers/units/`%`/`±`/`P`-values/chemical formulas/citations (`\cite`, `(Author, Year)`, `[N]`), flip negations (`fails to`, `not statistically significant`), or drop hedges (`preliminary`, `non-randomized`).

## 4-Step Workflow

### Step 1 — Build Workorder & Lock Terminology (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/prepare_translation_workorder.py \
  --out /app/work/translation_workorder.json --md-out /app/work/translation_workorder.md
```
Inspect `/app/work/translation_workorder.json`:
- Confirm `case_id`, `direction` (`en->zh` or `zh->en`), `output_contract`, `glossary_conflicts`, and `unreadable_pages`.
- Resolve every `glossary[]`, `candidate_acronyms[]`, and `recurring_terms[]` entry into a 1-to-1 `terminology_table` (`source_term -> target_term`, `locked: true`) before translating.

### Step 2 — Translate Segment-by-Segment (`bilingual_segments`)
Preserve exact `segment_id` and verbatim `source_text` across Title, Abstract, Headings, Body, Captions, and Conclusions:
- **Glossary Lock**: Use the identical `target_term` across every paragraph—never switch between incompatible variants (e.g., `固态电解质` vs `固体电解质`).
- **Parity Lock**: Preserve every number, unit (`°C`, `μm`, `mg/g`, `F/g`), `%`, `±`, `P`-value (`p = 0.072`), chemical/math formula (`Li7La3Zr2O12`, `$...$`), `\cite{...}` / `(Author, Year)` / `[N]`, and `Fig. N` / `Table N`.
- **Hedge & Polarity Lock**: Preserve negations and hedges (`not statistically significant`, `non-randomized`, `preliminary`, `fails to`, `may suggest`)—never strengthen to `proves`/`证实` or flip `<` vs `>`.
- **Academic Style**: Write natural idiomatic academic prose without literal translationese (`它被发现...`) or colloquialisms. Add `translation_notes` when disambiguating pronouns/clauses.

Write `/app/output/result.json` with `case_id`, `status`, `status_reason`, `result` (`direction`, `terminology_table`, `bilingual_segments`), `claims`/`evidence`, and `uncertainties`.

### Step 3 — Run Fast 1-Call Bilingual Quality Auditor (`< 0.5s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_bilingual_draft.py \
  --result-json /app/output/result.json \
  --workorder-json /app/work/translation_workorder.json \
  --out /app/work/audit_report.json
```
Fix any flagged `terminology_drift`, `cross_paragraph_term_drift`, `missing_number`, `percent_mismatch`, `plus_minus_mismatch`, `pval_mismatch`, `formula_mismatch`, `dropped_citation`, `altered_equation`, `potential_dropped_clause`, `reversed_comparison`, `negation_flip_risk`, `epistemic_strengthening`, `dropped_hedge_qualifier`, or `register_mismatch` once.

### Step 4 — Run Zero-Deadlock Validator (`< 0.5s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_translation_output.py \
  --out-dir /app/output --out /app/work/validation_report.json
```
- **Exit `1`**: missing/invalid `result.json`, empty deliverable, wrong `case_id`, missing required `output_contract` path, or placeholders (`TODO`/`TBD`/`FIXME`). Fix immediately.
- **Exit `0` + `warnings`**: advisory audit diagnostics—address genuine defects once without retry loops.

## Edge Cases & References
- **Scanned / Empty PDFs**: Never invent translations for `unreadable_pages`; mark `segment_status: "untranslatable"`, set `status: "partial"`, and list pages in `uncertainties`.
- **Glossary Conflicts**: Flag conflicting term mappings in `uncertainties` and resolve to one canonical `target_term`.
- **Long Multi-Page Documents**: Carry forward `terminology_table` and antecedent referents across pages without shifting `segment_id`.
- **Structured JSON / JATS XML**: Automatically segmented at paragraph/title/caption level (`no_case_json` supported).
- **Mixed Languages / Citations**: Keep author surnames, DOIs, chemical formulas, and equation labels verbatim while translating surrounding prose.
- Detailed rules & schemas: [translation-playbook.md](references/translation-playbook.md), [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json).
- Walkthrough: [synthetic_walkthrough.md](examples/synthetic_walkthrough.md), [synthetic_result_sample.json](examples/synthetic_result_sample.json).
