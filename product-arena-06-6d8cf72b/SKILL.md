---
name: structured-literature-notes
version: 2.1.0
description: >-
  Section-aligned scientific literature summarization and structured note-taking
  skill (product-arena-06-6d8cf72b, Reading 10). Auto-discovers PDF/DOCX/MD/XML/JSON
  papers, reconstructs dual-column reading order, builds native-heading section_summaries[],
  prerequisite-bound paper_card (problem, method, key_results_with_verbatim_numbers,
  assumptions_and_limitations, glossary_terms), granular knowledge_items[], bilingual
  terminology_map[], missing_detail_flags[], and /app/output/result.json + notes.md.
---

# Structured Literature Notes (`product-arena-06-6d8cf72b`, 文献总结与结构化笔记)
**对得上 · 留得住 · 找得回 · 用得上** — Transform scientific papers into section-aligned, prerequisite-bound, anchor-verified structured notes under `/app/output` (`result.json` + `notes.md`, zero unrequested sidecars). Scripts auto-discover `/input`, `/app/input`, `./input`, or `.` and never fabricate missing sections, numbers, or PDF page numbers.

## 4-Step Execution Protocol

### Step 1 — Inspect Structure, Dual-Column Order & Boundaries (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_paper_structure.py \
  --out /app/work/parsed_paper.json \
  --md-out /app/work/parsed_paper.md
```
Inspect `parsed_paper.json`:
1. **`headings[]` & `blocks[]`**: native heading skeleton and dual-column reading order (`pdftotext -bbox-layout`, layout de-interleaving, or pure-stdlib coordinate PDF fallback; plus `.docx`/`.md`/`.xml`/`.json`).
2. **`figures_tables_refs[]` & `terminology_candidates[]`**: Figure/Table/Equation anchors plus `Full Term (ABBR)` and bilingual `中文（English）` pairs.
3. **Boundary flags**: `encrypted`, `needs_ocr_pages[]`, `has_pdf_pages`, `encoding_issues[]` (CID/PUA glyphs).

### Step 2 — Synthesize Section Summaries, Paper Card & Knowledge Items (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_structured_notes.py \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output
```
*(Or pass `--draft /app/work/notes_draft.json` to merge refined domain prose with deterministic provenance anchors and live `output_contract` fields.)* Ensure outputs cover:
1. **`section_summaries[]` (对得上)**: preserve native heading sequence (`order_index` strictly increasing) with `purpose`, `method_or_approach`, `key_results`, `conclusions`, `conditions_and_prerequisites`, and `transition_from_prev`.
2. **`paper_card` & fine-grained fields (留得住)**: `problem`, `method`, `key_results_with_verbatim_numbers` (exact numbers + units), `assumptions_and_limitations`, `glossary_terms`, `data_and_corpus`, and `not_reported[]`.
3. **`knowledge_items[]` (用得上)**: granular `Concept`|`Variable`|`Method`|`Finding`|`Limitation` entries with `conditions`, `limitation_note`, and `verification_mode` (`machine_verifiable` vs `human_review_required`).
4. **`terminology_map[]` & `missing_detail_flags[]`**: unified bilingual terms plus explicit flags for unreported `sample_size`, `limitations`, figures/tables, or non-PDF pagination.

### Step 3 — Verify Provenance Anchors & `/app/output/result.json` (找得回)
- Honor exact `case_id` and every `output_contract` field (`deliverable`, `preserved_facts`, `evidence_map`, `change_log`, `result`, `evidence`, `status`, `status_reason`, `uncertainties`).
- Every `section_summaries[]`, `knowledge_items[]`, `key_results_with_verbatim_numbers[]`, `assumptions_and_limitations[]`, and `evidence[]` entry carries `source_id`, `section`, `paragraph_id`, and `verbatim_excerpt` copied directly from `parsed_paper.json`.
- Set integer `page` ONLY when `has_pdf_pages: true` (`page: null` otherwise). Set `status="success"` on clean readable papers; use `"partial"`/`"unreadable"` only when `encrypted`, `needs_ocr_pages`, or `encoding_issues` exist.

### Step 4 — Zero-Deadlock Validation (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_notes_output.py \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit `1` (fatal)**: missing/invalid `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, or `TODO`/`TBD`/`FIXME`/`lorem ipsum` placeholders.
- **Exit `0` (advisory `warnings[]`)**: section-order divergence, missing prerequisites, fabricated page on non-PDF, ungrounded excerpt/number, or boundary status checks.

## Boundary Matrix & References

| Boundary Case | Detection Signal | Handling Rule |
| --- | --- | --- |
| Encrypted PDF | `encrypted: true` | `status: "unreadable"`, log in `uncertainties[]` |
| Scanned pages (`< 40` chars) | `needs_ocr_pages: [...]` | `status: "partial"`/`"unreadable"`, never invent text |
| Multi-column PDF/text | `bbox-layout` / gutter / stdlib `(x,y)` | Reconstruct full-width bands + left column -> right column |
| Non-PDF source | `has_pdf_pages: false` | Use `paragraph_id` anchors with `page: null` |
| CID/PUA symbol artifacts | `encoding_issues: [...]` | Mark affected formulas/symbols `human_review_required` |

- **Prerequisite Retention Rule**: never record a finding without the enabling experimental conditions (`T`, `p`, `n`, loading, comparator, split).
- **References**: [section-alignment-guide.md](references/section-alignment-guide.md) | [notes-schema.json](references/notes-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
