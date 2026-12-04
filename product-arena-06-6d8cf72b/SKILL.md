---
name: structured-literature-notes
version: 1.0.0
description: >-
  Section-aligned scientific literature summarization and structured note-taking
  skill (product-arena-06-6d8cf72b, Reading 10). Preserves native paper heading
  skeletons, prerequisite conditions, comparable paper-card fields, deduplicated
  searchable knowledge items, terminology/alias maps, and verbatim source
  anchors with honest boundary reporting for missing, scanned, or non-PDF inputs.
---

# Structured Literature Notes & Paper Card Builder (Reading 10)

Follow this 5-step protocol for every case (`/input/case.json`, `task.md`, and supplied paper files). Work under `/app/work`, write final outputs to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields, plus `notes.md` when requested), and never invent missing sections, conditions, or page numbers.

---

## Step 1 — Inspect Paper Structure, Layout & Boundaries

Run the zero-dependency structure inspector first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_paper_structure.py \
  --input-dir /input \
  --out /app/work/parsed_paper.json \
  --md-out /app/work/parsed_paper.md
```
Confirm from `/app/work/parsed_paper.json`:
- `case_id`, `output_contract`, and specific questions or note formats requested in `task.md`.
- Extracted `headings[]` skeleton, `blocks[]` in reading order (handling multi-column PDFs when `pdftotext -bbox-layout` is available), `figures_tables_refs[]`, and `terminology_candidates[]`.
- Boundary flags: `encrypted`, `needs_ocr_pages[]`, `has_pdf_pages`, and `encoding_issues[]`. Never guess text for encrypted or un-OCR'd scanned pages.

---

## Step 2 — Build Section-Aligned Summaries (`section_summaries[]`)

Follow [section-alignment-guide.md](references/section-alignment-guide.md):
- Preserve the paper's **native heading order and hierarchy** (`section_id`, `heading`, `heading_level`, `order_index`); never force an incompatible generic template over the paper's actual structure.
- Record per-section `purpose`, `method_or_approach`, `key_results`, `conclusions`, `conditions_and_prerequisites`, and `transition_from_prev` so argumentative flow stays intact.

---

## Step 3 — Assemble Comparable Paper Card & Searchable Knowledge Items

Draft `/app/work/notes_draft.json` (or enrich the builder output):
1. **`paper_card`**: Standardized comparable fields: `research_question`, `data_and_corpus`, `method_and_conditions` (explicit prerequisites under which conclusions hold), `key_findings` (numbers + units), `limitations_and_boundaries`, and `not_reported[]`.
2. **`knowledge_items[]`**: Atomic searchable entries (`Concept` | `Variable` | `Method` | `Finding` | `Limitation`) with `canonical_term`, `aliases[]`, `summary`, `conditions`, `verification_mode` (`machine_verifiable` vs `human_review_required`), and exact provenance anchor.
3. **`terminology_map[]`**: Resolve abbreviations (`Full Term (ABBR)`) and synonyms to prevent duplicate or conflicting entries.

---

## Step 4 — Compile `/app/output/result.json` & Reusable Notes

```bash
python3 -B /skills/weekly-skill/scripts/build_structured_notes.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_paper.json \
  --draft /app/work/notes_draft.json \
  --out-dir /app/output
```
Verify every claim/note carries `evidence[]` with `source_id`, `section`, `paragraph_id` (and integer `page` only if `has_pdf_pages: true`), and `verbatim_excerpt` copied directly from `parsed_paper.json`. Mark missing figures/tables/formulas or non-reported fields honestly in `uncertainties[]` and `status` (`"success"` | `"partial"` | `"unreadable"` | `"cannot_determine"` | `"failed"`).

---

## Step 5 — Run 10-Point Deterministic Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_notes_output.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (missing `case_id` or `output_contract`, section order mismatch against extracted headings, missing prerequisite/condition fields, ungrounded `verbatim_excerpt`, fabricated `page` on non-PDF input, false `"success"` on unreadable pages, or placeholders) until exit code `0`.
