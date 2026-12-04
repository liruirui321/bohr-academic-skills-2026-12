# Scientific Literature Translation Playbook (Reading 03)

## 1. Four Core Quality Pillars

1. **Terminology Stability (术语稳)**: Every glossary term (`terminology_table`) keeps one locked translation across Title, Abstract, Body, Captions, Tables, and Conclusions.
2. **Segment Completeness (段落全)**: Every semantic segment in `translation_workorder.json` maps 1-to-1 to a `bilingual_segments` entry with exact `segment_id`, `page`, and `section`. Zero skipped, merged, or duplicated segments.
3. **Relational & Factual Precision (关系准)**: Preserve referents, negations (`not`, `never`, `without`, `non-significant`), qualifiers (`only if`, `unless`, `except`), causal/concessive connectives (`because`, `although`, `whereas`), numbers, units, equations, figure/table numbers, and citation indices verbatim.
4. **Verifiable Provenance & Honest Uncertainty (可核验)**: Link each segment back to `(source_document_id, page, section, segment_id)` with `translation_notes` for complex clauses; mark unreadable/ambiguous passages explicitly in `uncertainties`.

---

## 2. Segmentation & Context Carryover Rules

- For PDFs, reconstruct true column order (`pdftotext -bbox-layout` column gutter sorting + header/footer stripping) BEFORE paragraph segmentation so sentences never scramble across columns.
- Keep captions (`Fig. N`, `Table N`), headings, footnotes, and body paragraphs as distinct `segment_id` items (`S001`, `S002`, ...) so figure/table text is never silently omitted.
- When translating long documents across chunks, carry forward the locked `terminology_table` plus the preceding segment's referent context without altering `segment_id` boundaries.

---

## 3. 10-Point Pre-Delivery Deterministic Checks (`validate_translation_output.py`)

1. Valid UTF-8 `result.json` with exact `case_id` and all `output_contract` files/fields present.
2. Valid `status` enum + non-empty `status_reason`.
3. 1-to-1 `segment_id` coverage matching `translation_workorder.json` (zero missing, zero duplicate).
4. Exact `source_text` preservation per segment (prevents source alteration).
5. Locked terminology enforcement: every locked `source_term` appearing in `source_text` must realize its locked `target_term` (or declared alias) in `translated_text`, with zero conflicting translations in `terminology_table`.
6. Numeric fidelity: all non-citation numbers in `source_text` appear in `translated_text`.
7. Citation & figure/table/equation number preservation (`[12]`, `Fig. 1`/`图 1`, `Table 2`/`表 2`).
8. Negation & restriction guard: negation/limitation markers in `source_text` must have matching polarity markers in `translated_text`.
9. Target language script verification (`en->zh` contains CJK; `zh->en` contains Latin).
10. Zero placeholder strings (`TODO`, `TBD`, `placeholder`, `lorem ipsum`) and honest `uncertainties` propagation.
