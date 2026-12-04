# Scientific Literature Translation Playbook (V2 / Reading 03)

## 1. Multi-Format Segmentation (`prepare_translation_workorder.py`)
- Auto-discovers `/input`, `/app/input`, `./input`, or `cwd`; works cleanly with or without `case.json`.
- Extracts paragraph-level segments cleanly from PDFs (`PyMuPDF` -> `pdftotext -bbox-layout` -> `pypdf` -> stdlib), `material.json` (`paragraphs`/`sections`/`blocks`/`segments`), JATS XML (`<article-title>`, `<p>`, `<caption>`), DOCX, and Markdown/TXT—never stringifying raw JSON objects.
- Attaches `protected_tokens` (`numbers`, `units`, `citations`, `figure_table_refs`, `equations`, `negation_cues`) and `candidate_acronyms` to every segment.

## 2. Fast 1-Call Bilingual Quality Auditor (`audit_bilingual_draft.py`)
Runs locally in `<0.5s` with zero external calls:
1. **Terminology Consistency**: Verifies all locked terms in `terminology_table` / `glossary` appear consistently across title, abstract, body, and captions, and flags conflicting translations for the same `source_term`.
2. **Numeric / Unit / Citation / Equation Lock**: Checks numeric parity (handling `.05` vs `0.05` and `,` grouping), unit preservation (`°C`/`℃`, `μm`/`µm`, `mg/g`, `mV`, `kPa`, `%`), `[N]` citations, `Fig. N`/`Table N`/`Eq. (N)` indices, and inline `$...$` LaTeX.
3. **Dropped-Clause & Reversed-Comparison Detector**: Flags multi-sentence segments collapsed to 1 short clause, negation polarity flips (`not`/`without`/`unless` vs `不/未/无/非/仅/除非`), and directional reversals (`higher`/`increase` vs `低于`/`减少`, `p < 0.05` vs `>`).
4. **Discourse-Register Guard**: Flags informal colloquial filler inside formal academic translations.

## 3. Zero-Deadlock Validation (`validate_translation_output.py`)
- **Exit 1 ONLY on**: missing/invalid `result.json`, empty deliverable (or missing required `output_contract` path), `case_id` mismatch when `case.json` specifies one, or unreplaced placeholder strings (`TODO`, `TBD`, `FIXME`, `placeholder`, `lorem ipsum`).
- **Exit 0 with `warnings`**: surfaces all `audit_bilingual_draft` findings as advisory diagnostics without triggering agent retry loops.
