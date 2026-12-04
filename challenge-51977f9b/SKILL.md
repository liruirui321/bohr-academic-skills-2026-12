---
name: systematic-literature-review-auditor
version: 2.0.0
description: >-
  Bilingual (CN+EN) reproducible systematic literature review protocol and audit skill
  (challenge-51977f9b). Auto-discovers multi-format corpora, decomposes research questions
  into structured Boolean queries, locks clause-level I/E criteria, enforces two-stage
  PRISMA screening conservation, extracts PICO/PECOS, RoB domain cues, and inter-study
  conflict pairs, and produces evidence-linked synthesis under dynamic output contracts.
---

# Systematic Literature Review Auditor｜系统性文献综述审计 (`challenge-51977f9b`)

Follow this **4-step** workflow for every systematic review case (`/input` or auto-discovered corpus). Work under `/app/work` (or `./work`), write final deliverables to `/app/output` (or `./output`), and honor **every** field and file path in `case.json`'s `output_contract`. Never fabricate citations, unverified global completeness, or unexecuted experimental results.

**Target Failure Modes Eliminated｜核心杜绝的五类失效**：
1. **检索式退化 (Query degeneration)** → Output structured Boolean blocks with DBs, fields, synonyms, dates, and language bounds—never a flat keyword string.
2. **标准漂移与漏记 (Criteria drift & opaque exclusions)** → Lock `I/E` clauses upfront with priority rules; preserve `E_UNAVAILABLE_FULLTEXT`.
3. **质量评价空泛 (Bare `"high quality"` labels)** → Score explicit RoB dimensions with verbatim `evidence_locator` and `synthesis_weight_impact`.
4. **论断无回链或隐瞒冲突 (Unlinked claims / cherry-picking)** → Bind claims strictly to `included_studies[]` and report `conflicting_evidence[]`.
5. **边界越界 (Global overclaim)** → Stay strictly bounded to observed local sources (`local_bounded_sources`) and distinguish facts from inferences.

---

## Step 1 — Inventory Corpus & Pre-Extracted Signals｜盘点语料与预提取信号

Run the `< 2s` deterministic auditor **once** (auto-discovers `/input`, `/app/input`, `./input`, or cwd; tolerates missing `case.json`):

```bash
python3 -B /skills/weekly-skill/scripts/audit_systematic_review.py \
  --out /app/work/sr_audit.json \
  --md-out /app/work/sr_report.md
```
*(Outside `/app`, omit `--out`/`--md-out` or pass `./work/sr_audit.json`; pass `--input-dir <dir>` only when targeting a custom path.)*

Read `/app/work/sr_audit.json` and verify:
- `case_id` and dynamic `output_contract` paths/fields (deliver **all** required paths/fields).
- `file_inventory` & `pdf_previews` across `.pdf` (`pdftotext` + `fitz`), `.txt`, `.md`, `.jsonl`, `.bib`, `.ris`, `.csv`, `.tsv`, `.json`.
- Per-record `profile_and_rob`: `study_design`, `sample_size_mentions`, `outcome_direction` (`positive`/`negative`/`null`/`mixed`/`unclear`), and `rob_cues` across `selection_bias`, `measurement_validity`, `confounding_control`, `reporting_completeness`.
- `conflicting_evidence_candidates[]` and `unavailable_fulltext_ids[]` (never silently drop unavailable full texts).

---

## Step 2 — Structure Search Queries & Lock I/E Clauses｜构造检索式并锁定纳排条款

1. **PICO/PECOS & Search Strategy (`result.search_strategy[]`)**:
   - Decompose the research question into `question_decomposition`: Population/Subject, Intervention/Exposure/Method, Comparator, Outcome/Metric, and Study Design.
   - Every entry in `search_strategy[]` must specify: `query_id`, `databases[]`, `search_fields[]`, `boolean_query`, `synonyms_and_controlled_terms[]`, `time_window`, `language_filter`, and `clause_intent`.
   - When operating on a local corpus snapshot without live search APIs, document the local boundary honestly; never claim exhaustive worldwide coverage.

2. **Clause-Level I/E Criteria (`result.ie_criteria`)**:
   - Define `inclusion[]` (`I1..In`) and `exclusion[]` (`E1..Em`) with explicit priority/tie-break order **before** screening. Use standard codes from [ie-and-rob-taxonomy.json](references/ie-and-rob-taxonomy.json) (e.g., `E_OUTSIDE_TIME_WINDOW`, `E_WRONG_STUDY_TYPE`, `E_UNAVAILABLE_FULLTEXT`).
   - Log any mid-review amendment or dual-screener disagreement in `uncertainties[]` (`protocol_amendment` or `screening_disagreement`); never silently relax criteria.

---

## Step 3 — Reconcile PRISMA Flow, RoB Appraisal & Synthesis｜筛选守恒、偏倚评价与回链综合

1. **Two-Stage Screening Conservation (`result.screening_flow` & `excluded_records[]`)**:
   - Deduplicate by DOI → PMID → normalized title + year (`identified_raw - duplicates_removed == screened_title_abstract`).
   - Conserve two-stage flow:
     - `screened_title_abstract - excluded_title_abstract == fulltext_assessed`
     - `fulltext_assessed - excluded_fulltext == included_count`
   - Every `excluded_records[]` entry must include `record_id`, `decision_stage` (`title_abstract` or `full_text`), `violated_clause_id`, `exclusion_reason`, and `screener`. Retain `E_UNAVAILABLE_FULLTEXT` explicitly.

2. **Multi-Dimension Quality / RoB Appraisal (`result.included_studies[]`)**:
   - For every included study, evaluate `>= 2` explicit dimensions (`selection_bias`, `measurement_validity`, `confounding_control`, `reporting_completeness`), recording per-dimension `rating` (`low_risk`, `moderate_concern`, `high_risk`, `unclear`) and verbatim `evidence_locator` (combining `rob_cues` with full-text inspection).
   - State `overall_quality` and `synthesis_weight_impact` (how bias/quality tempers conclusion weight). Never write bare `"high quality"` assertions.

3. **Bounded Synthesis, Conflicts & Gaps (`synthesis_claims[]`, `conflicting_evidence[]`, `research_gaps[]`, `evidence[]`)**:
   - Bind every `synthesis_claims[]` item to `supporting_record_ids[]` strictly inside `included_studies[]`, labeled `direct_source_fact`, `bounded_inference`, or `cannot_determine`.
   - Adjudicate every `conflicting_evidence_candidates[]` pair in `conflicting_evidence[]` by comparing study design, sample size, and RoB rather than cherry-picking positive findings.
   - Ground `evidence[]` with exact `source_document_id`, `locator`, and `verbatim_excerpt` copied verbatim from `/input` or `sr_audit.json`.

---

## Step 4 — Deliver Contract Artifacts & Validate Once｜交付契约产物并单次校验

1. Write `/app/output/result.json` (see [output-schema.json](references/output-schema.json)) containing:
   - `case_id` (matching `case.json` when provided), `status` (`success` | `partial` | `cannot_determine` | `failed`), `status_reason`, `result`, `evidence[]`, and `uncertainties[]`.
   - All custom fields/paths declared in `case.json`'s `output_contract` (if Office/diagram outputs are required, also generate rendered PDF/PNG previews for inspection).
2. Run the non-deadlocking validator **once**:

```bash
python3 -B /skills/weekly-skill/scripts/validate_sr_output.py \
  --audit-json /app/work/sr_audit.json \
  --out /app/work/validation_report.json
```

- **Exit `1` (`critical_errors` non-empty)** triggers **only** on: missing/invalid `result.json`, empty `result` or missing/empty required `output_contract` path, `case_id` mismatch, or unreplaced placeholder text (`TODO`/`TBD`/`FIXME`/`lorem ipsum`/`placeholder`/`[insert`). Fix any critical error immediately.
- **Exit `0` with `warnings[]`** emits advisory PRISMA/RoB/excerpt diagnostics—address genuine gaps cleanly and **never** enter blind retry loops.

### Exception & Boundary Quick Reference｜异常与边界速查

| Exception｜异常情形 | Required Action｜处置要求 |
| --- | --- |
| `identified_raw == 0` or search timeout | Set `status: "cannot_determine"` or `"partial"`, keep Boolean queries, log in `uncertainties[]`. |
| `unavailable_fulltext_ids` non-empty | Retain under `E_UNAVAILABLE_FULLTEXT`, set `status: "partial"` unless scope excludes them, log target IDs. |
| `conflicting_evidence_candidates` non-empty | Populate `result.conflicting_evidence[]` comparing design, `n`, and RoB; avoid one-sided conclusions. |
| Missing `case.json` or PDF needs OCR (`needs_ocr: true`) | Proceed via auto-discovery without fabrication; note metadata/OCR boundary in `uncertainties[]`. |

For detailed rubrics, taxonomy codes, and synthetic walkthroughs, see [sr-protocol-playbook.md](references/sr-protocol-playbook.md) and [synthetic_walkthrough.md](examples/synthetic_walkthrough.md).
