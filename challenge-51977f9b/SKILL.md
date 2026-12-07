---
name: systematic-literature-review-auditor
version: 3.0.0
description: >-
  Reproducible systematic literature review protocol, screening, RoB, GRADE, and synthesis skill
  (challenge-51977f9b). Decomposes PICO/PECO questions into structured Boolean queries, enforces
  PRISMA 2020 retrieval/eligibility conservation, attributes domain-level RoB (RoB 2 / ROBINS-I /
  NOS) without guessing low-risk on unreported domains, triangulates quantitative effects &
  sensitivity strata, assesses 5-domain GRADE certainty, and emits grounded /app/output/result.json.
---

# Systematic Literature Review Auditor (`challenge-51977f9b`)

Execute this 4-step reproducible review workflow on `/input/case.json`, `/input/task.md`, and local corpora (`.json`, `.csv`, `.tsv`, `.bib`, `.ris`, `.pdf`). Work under `/app/work`, deliver `/app/output/result.json` (preserving `case_id` and `output_contract`), and never fabricate citations, `I²`, RoB judgments, or global completeness.

## Core Methodological Guarantees
1. **PRISMA 2020 Reconciliation**: Maintain exact arithmetic (`identified_raw - duplicates_removed == screened_title_abstract`, `screened_title_abstract - excluded_title_abstract == fulltext_assessed`, `fulltext_assessed - excluded_fulltext == included_count`) plus retrieval/reason breakdown in `prisma_audit`.
2. **Quantitative & Sensitivity Triangulation**: Extract `quantitative_result`, `confidence_interval`, `p_value`, `secondary_outcomes_missing`, and `sensitivity_stratification` (`rct_benchmark_cohort` vs `observational_case_series`), keeping unreported `I²` as `not_reported_in_local_corpus`.
3. **Evidence-Grounded Domain RoB**: Select `RoB 2` (RCT), `ROBINS-I / NOS` (observational/cohort), or `Case_Series_Checklist`; mark unreported domains `unclear` instead of guessing `low_risk`, and calibrate `evidence_grade` + `limitations[]`.
4. **5-Domain GRADE Certainty**: Assess `risk_of_bias`, `inconsistency`, `indirectness`, `imprecision`, and `publication_bias` plus upgrade criteria in `grade_assessment` (`High / Moderate / Low / Very Low`).

## Step 1 — Audit Local Corpus, Screen & Synthesize
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_systematic_review.py \
  --input-dir /input \
  --out /app/work/sr_audit.json \
  --md-out /app/work/sr_report.md
```
Inspect `observed_screening_flow`, `prisma_audit`, `synthesis_matrix[]`, `conflicting_evidence[]`, `heterogeneity_summary`, `grade_assessment`, and `unavailable_fulltext_ids[]`. Never claim `"100% global literature completeness"` on bounded local files.

## Step 2 — Review Queries, I/E Clauses & Bounded Gaps
Consult [sr-protocol-playbook.md](references/sr-protocol-playbook.md) and [ie-and-rob-taxonomy.json](references/ie-and-rob-taxonomy.json). Optionally write `/app/work/sr_notes.json` for protocol amendments:

| Condition / Exception | Required Action | Strictly Forbidden |
| --- | --- | --- |
| Clean complete corpus | Keep `status="success"`, zero unscreened leftovers | Over-marking `partial` |
| Unavailable full text / paywall | Exclude via `E_UNAVAILABLE_FULLTEXT`, set `partial` | Silently dropping record |
| Scanned PDF (no text layer) | Flag `needs_ocr: true` in `pdf_previews` & `uncertainties` | Fabricating OCR text |
| Conflicting outcomes across studies | Populate `conflicting_evidence[]` & sensitivity strata | Smoothing over contradictions |
| Missing primary or secondary metric | Emit `cannot_determine` claim & `research_gaps[]` | Fabricating effect sizes / `I²` |
| Unreported RoB domain detail | Rate domain `unclear` with source locator | Guessing `low_risk` blindly |

## Step 3 — Assemble `/app/output/result.json` & Report
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_sr_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/sr_audit.json \
  --out-dir /app/output
```
Populates `case_id`, `status`, `status_reason`, `result` (including `prisma_audit`, `synthesis_matrix`, `heterogeneity_summary`, `grade_assessment`, `conflicting_evidence`), grounded `evidence[]`, `uncertainties[]`, and `output_contract` fields. See [output-schema.json](references/output-schema.json).

## Step 4 — Deterministic 10-Point Validation
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_sr_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/sr_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Critical gates (`exit 1`)**: `case_id` mismatch, broken PRISMA conservation, missing `violated_clause_id`, < 2 RoB dimensions, claim citing excluded IDs, ungrounded `verbatim_excerpt`, placeholders (`TODO`/`TBD`), invalid `grade_assessment`, or global overclaims.
- **Advisory (`exit 0`)**: optional `output_contract` fields recorded in `warnings`.

## Output Deliverables & Traceability
- `/app/output/result.json`: `case_id`, `status`, `status_reason`, `result`, `evidence[]`, `uncertainties[]`.
- `/app/output/sr_report.md`: PRISMA 2020 summary, synthesis matrix, sensitivity stratification, and GRADE certainty.
- **References**: [sr-protocol-playbook.md](references/sr-protocol-playbook.md) | [ie-and-rob-taxonomy.json](references/ie-and-rob-taxonomy.json) | [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
