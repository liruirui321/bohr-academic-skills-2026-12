---
name: literature-quality-appraisal-auditor
version: 1.0.0
description: >-
  Source-bound literature quality appraisal and screening audit skill (challenge-bace1c46).
  Inventories local PDFs, Crossref/EuropePMC/publisher payloads, reference graphs, and
  organizer-local incremental import states; builds auditable Dimension-Judgment-Evidence-Grade
  tables across study design, evidence sufficiency, risk of bias, and reporting completeness;
  anchors every judgment to verbatim page/section/table excerpts; enforces strict abstention
  ("insufficient_evidence") on abstract-only or missing-fulltext items; and never fabricates
  live remote coverage, global novelty, or unobserved citations.
---

# Literature Quality Appraisal & Source-Bound Audit (`challenge-bace1c46`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied local documents, PDFs, Crossref/EuropePMC/publisher responses, retained reference graphs, and incremental import state manifests). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate full-text details, remote live coverage, or global novelty claims.

---

## Step 1 — Inventory Corpus, Text Availability & Source Provenance

Run the zero-dependency corpus & text-availability inspector first:
```bash
python3 -B /skills/weekly-skill/scripts/inventory_and_assess_corpus.py \
  --input-dir /input \
  --out /app/work/quality_inventory.json \
  --md-out /app/work/quality_inventory.md
```
Confirm from `/app/work/quality_inventory.json`:
- `case_id`, `output_contract`, research question, and screening/appraisal scope in `task.md` and `case.json`.
- For each document (`documents[]`): actual `text_availability` (`"full_text"`, `"abstract_only"`, `"metadata_only"`, `"unreadable"`), detected `study_design_hint`, `is_preprint`, `is_retracted`, and `metadata_conflicts`.
- Separate **query/screening provenance** (`search_rounds[]`, `reference_graph_edges`) from **organizer-local `incremental_import_states`**—never misclassify local incremental imports as remote query hits, and never claim live remote database coverage.

---

## Step 2 — Select Design-Specific Appraisal Rubric & Screening Rationale

Load [appraisal-rubrics.json](references/appraisal-rubrics.json) and [quality-appraisal-playbook.md](references/quality-appraisal-playbook.md):
- Match the document's **actual reported study design** (`rct`, `observational_cohort`, `cross_sectional`, `diagnostic_accuracy`, `systematic_review`, `preclinical_experimental`, or `unknown_design`).
- Record transparent **screening/selection provenance** (`included` / `excluded` / `needs_fulltext_screening`, source DB/round or reference-graph link, relevance rationale, and missing metadata flags).
- Cover all **4 mandatory quality dimension groups** for every appraised paper:
  1. `study_design` (question clarity, comparator/control validity, design-conclusion alignment)
  2. `evidence_sufficiency` (sample size/power, sampling frame, measurement/outcome definition, statistical validity)
  3. `risk_of_bias` (selection, performance/confounding, attrition/missingness, selective reporting)
  4. `reporting_completeness` (methods transparency, conflicts/funding, data/code availability, limitations)

---

## Step 3 — Anchor Every Judgment to Verbatim Evidence & Enforce Abstention

For every checkpoint within the 4 dimension groups, output a structured tuple:
`(dimension_id, checkpoint, judgment, rob_status, evidence_locator, verbatim_excerpt, rationale)`:
- Allowed `rob_status` values: `"definitely_present"`, `"probably_present"`, `"no_indication"`, `"insufficient_evidence"`.
- **Mandatory Abstention Rule**: If `text_availability` is `"abstract_only"`, `"metadata_only"`, or `"unreadable"` (or if the Methods/Results/Tables required for a checkpoint are absent), you MUST set `judgment: "cannot_evaluate"` and `rob_status: "insufficient_evidence"`. Never infer `"adequate"` or `"no_indication"` from an abstract or title!
- Every non-insufficient judgment MUST carry an exact `evidence_locator` (`source_document_id`, `page`/`section`/`table`/`paragraph_id`) and a verbatim `verbatim_excerpt` copied directly from the local source.

---

## Step 4 — Aggregate Transparent Grades & Assemble `/app/output/result.json`

1. Derive `overall_grade` (`"high"`, `"moderate"`, `"low"`, `"critical_flaw"`, or `"cannot_determine"`) strictly from the explicit aggregation rules in [appraisal-rubrics.json](references/appraisal-rubrics.json) and record `grade_rationale` showing how dimension ratings map to the overall grade. Never emit an unexplained standalone label.
2. Assemble `/app/output/result.json` with:
   - `case_id`, all `output_contract` fields, `status` (`"success" | "partial" | "cannot_determine" | "failed"`), `status_reason`.
   - `result`: `corpus_screening_summary`, `source_provenance_boundary` (`live_remote_coverage: "not_checked_offline"`, separated `query_rounds` vs `incremental_import_states`), `appraisals[]` (per-document `dimensions`, `overall_grade`, `grade_rationale`, `missing_evidence_items`, `human_review_flags`), and `cross_document_synthesis`.
   - `evidence[]`: verbatim source-grounded excerpts.
   - `uncertainties[]`: abstract-only items, paywalled/missing PDFs, preprints, retractions, metadata conflicts, and items requiring human adjudication (`manual_review_target`).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_quality_output.py \
  --case-json /input/case.json \
  --inventory-json /app/work/quality_inventory.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (missing dimension group, isolated grade without `grade_rationale`, fabricated full-text judgment on an `abstract_only` document, ungrounded `verbatim_excerpt`, live-remote/global-novelty claim, or placeholder text) until exit code `0`.
