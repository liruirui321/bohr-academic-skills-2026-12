# Section Alignment, Prerequisite Preservation & Verification Guide

## 1. Preserving the Paper's Own Skeleton ("对得上")
- Extract `headings[]` in document reading order and keep `section_summaries[]` aligned to those exact section titles and levels (`1`, `1.1`, `Methods`, `Results`, etc.).
- Record `transition_from_prev` explaining how each section builds on the previous section (e.g., how Methods operationalize gaps raised in Introduction, or how Discussion qualifies Results).
- Never merge distinct sections or reorder Results ahead of Methods when summarizing.

## 2. Capturing Conditions & Prerequisites ("留得住")
- Every key finding in `paper_card.key_findings` and `knowledge_items[]` must be paired with its enabling conditions (`conditions` / `method_and_conditions`): sample size, temperature, catalyst loading, model hyperparameters, baseline comparator, or dataset split.
- Explicitly distinguish reported limitations from items simply omitted by authors (`not_reported[]`).

## 3. Granular Anchors ("找得回")
- Every `section_summaries[]` entry and `knowledge_items[]` entry binds a `provenance_anchor`:
  - `source_id`
  - `section`
  - `paragraph_id` (or `block_id`)
  - `page` (1-indexed integer ONLY when `has_pdf_pages` is `true`; `null` otherwise)
  - `figure_or_table_ref` (if referencing a table or figure)
  - `verbatim_excerpt` copied directly from the source text.

## 4. Machine-Verifiable vs. Human-Review Classification ("用得上")
- `machine_verifiable`: Exact verbatim definitions, numerical table values, explicit section headings, and abbreviation pairs `Full Term (ABBR)` checked deterministically against source text.
- `human_review_required`: Cross-figure visual interpretations, scanned OCR passages with low confidence, implicit causal interpretations, or missing supplementary methodology.
