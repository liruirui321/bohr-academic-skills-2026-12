---
name: structured-literature-notes
version: 2.0.0
description: >-
  Section-aligned scientific literature summarization and structured note-taking
  skill (product-arena-06-6d8cf72b, Reading 10). Auto-discovers PDF/DOCX/MD/XML/JSON
  papers, reconstructs column-aware reading order, builds native-heading section_summaries[],
  prerequisite-bound paper_card, granular claim-evidence-limitation knowledge_items[],
  bilingual terminology_map[], explicit missing_detail_flags[], and delivers
  /app/output/result.json + notes.md honoring live output_contract fields.
---

# Structured Literature Notes & Paper Card Builder (`product-arena-06-6d8cf72b`, V2)
# 文献总结与结构化笔记：对得上 · 留得住 · 找得回 · 用得上

Follow this **4-step protocol** to transform scientific papers into section-aligned, prerequisite-bound, anchor-verified structured notes. Scripts auto-discover `/input`, `/app/input`, `./input`, or `.` and default outputs to `/app/output` (or `./output` locally). Never fabricate missing sections, conditions, or PDF page numbers.

---

## Step 1 — Inspect Paper Structure, Reading Order & Boundaries (对齐章节与边界)

Run the fast (`< 1s`) structure & layout inspector:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_paper_structure.py \
  --out /app/work/parsed_paper.json \
  --md-out /app/work/parsed_paper.md
```
*(In a local non-`/app` workspace, use relative paths `skills/weekly-skill/scripts/...`, `--out work/parsed_paper.json`, `--md-out work/parsed_paper.md`.)*

Inspect `parsed_paper.json` for:
1. **`headings[]` & `blocks[]`**: native heading hierarchy and column-aware reading order (`pdftotext -bbox-layout` for 2-column PDFs, plus `.docx`/`.md`/`.xml`/`.json`).
2. **`figures_tables_refs[]` & `terminology_candidates[]`**: Figure/Table/Equation anchors plus English `Full Term (ABBR)` and Chinese bilingual term pairs `中文（English）`.
3. **Boundary flags**: `encrypted`, `needs_ocr_pages[]`, `has_pdf_pages`, and `encoding_issues[]` (CID/PUA glyphs). Never guess text for encrypted or un-OCR'd scanned pages.

---

## Step 2 — Synthesize Section Summaries, Paper Card & Knowledge Items (结构化抽取)

Run the note synthesizer (or refine `/app/work/notes_draft.json` first and pass `--draft`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_structured_notes.py \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output
```
*(If you author a refined `/app/work/notes_draft.json`, pass `--draft /app/work/notes_draft.json` to merge your domain prose with deterministic provenance anchors and `output_contract` fields.)*

Ensure the synthesized notes cover all 5 core structures:
1. **`section_summaries[]` (对得上)**: preserve the paper's **native heading order** (`order_index` strictly increasing) with `purpose`, `method_or_approach`, `key_results`, `conclusions`, `conditions_and_prerequisites`, and `transition_from_prev`.
2. **`paper_card` (留得住)**: comparable cross-paper fields (`research_question`, `data_and_corpus`, `method_and_conditions`, `key_findings` with numbers/units, `limitations_and_boundaries`, `not_reported[]`).
3. **`knowledge_items[]` (用得上)**: granular claim-evidence-limitation entries (`Concept` | `Variable` | `Method` | `Finding` | `Limitation`) with `conditions`, `limitation_note`, and `verification_mode` (`machine_verifiable` vs `human_review_required`).
4. **`terminology_map[]`**: bilingual term/abbreviation map preventing duplicate or conflicting concepts.
5. **`missing_detail_flags[]`**: explicit flags for unreported `sample_size`, missing `limitations`, unparsed figures/tables, or non-PDF pagination.

---

## Step 3 — Verify Provenance Anchors & `/app/output/result.json` Compliance (找得回)

Check `/app/output/result.json` and `/app/output/notes.md`:
1. **Always deliver `/app/output/result.json`** preserving exact `case_id` and **every field required by live `case.json["output_contract"]`** (including `deliverable`, `preserved_facts`, `evidence_map`, `change_log`, `result`, `evidence`, `status`, `status_reason`, `uncertainties`).
2. **Exact provenance anchors**: every `section_summaries[]`, `knowledge_items[]`, and `evidence[]` entry carries `source_id`, `section`, `paragraph_id`, and `verbatim_excerpt` copied directly from `parsed_paper.json`.
3. **Pagination honesty**: include integer `page` ONLY when `has_pdf_pages: true`; leave `page: null` for `.md`/`.docx`/`.xml`/`.json` inputs.
4. **Honest status**: use `"partial"` or `"unreadable"` when `encrypted`, `needs_ocr_pages`, or `encoding_issues` exist.

---

## Step 4 — Verify Deliverables Without Deadlocks (复核交付)

Run the zero-deadlock validator:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_notes_output.py \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

- **Exit `1` (blocking)**: missing/invalid `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, or placeholder stubs (`TODO`/`TBD`/`FIXME`/`lorem ipsum`). Fix immediately.
- **Exit `0` with `warnings[]`**: inspect any section-order, prerequisite, pagination, or excerpt-grounding warning and refine notes if within budget.

---

## Reference Map & Boundary Handling Table

| Boundary Case (边界情形) | Detection Signal (识别信号) | Handling Rule (处置规范) |
| --- | --- | --- |
| Encrypted PDF | `encrypted: true` | Set `status: "unreadable"`, log in `uncertainties[]` |
| Scanned pages (`< 40` chars) | `needs_ocr_pages: [...]` | Set `status: "partial"`/`"unreadable"`, never invent text |
| Multi-column PDF | `pdftotext -bbox-layout` | Reconstruct `(top_full -> left_col -> right_col -> bottom_full)` reading order |
| Non-PDF source | `has_pdf_pages: false` | Use `paragraph_id` anchors with `page: null` |
| CID/PUA symbol artifacts | `encoding_issues: [...]` | Mark affected formulas/symbols for `human_review_required` |

- **Prerequisite Retention Rule (保留成立条件)**: never summarize a finding without recording the experimental conditions (`T`, `p`, `n`, catalyst loading, baseline) under which it holds.
- **Language & Bilingual Consistency**: respond in the language requested by `task.md`/`case.json` while preserving original source terminology and abbreviations in `terminology_map[]`.
- **Flexible Workspace Shorthand**: when running inside a local sandbox with `skills/weekly-skill/`, substitute `skills/weekly-skill/scripts/...`, `work/`, and `output/`; scripts auto-discover `--input-dir` and `--case-json` without scanning unrelated directories.
- [references/section-alignment-guide.md](references/section-alignment-guide.md): heading alignment, condition retention & verification-mode rules.
- [references/notes-schema.json](references/notes-schema.json): full `result.json` schema.
- [examples/synthetic_walkthrough.md](examples/synthetic_walkthrough.md): synthetic end-to-end walkthrough.
- **Strict Non-Fabrication**: never guess OCR text, invent missing figures/tables, or fabricate page numbers on non-PDF inputs.
