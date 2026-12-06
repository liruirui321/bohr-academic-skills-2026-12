---
name: systematic-literature-review-auditor
version: 2.0.0
description: >-
  Reproducible systematic literature review protocol, screening, and synthesis skill
  (challenge-51977f9b). Decomposes research questions into structured Boolean queries,
  locks clause-level I/E criteria with strict PRISMA count conservation, calibrates
  multi-dimension RoB and evidence grades by study design, builds a quantitative vs
  qualitative synthesis matrix, detects conflicting evidence, and emits grounded
  /app/output/result.json cleanly.
---

# Systematic Literature Review Auditor (`challenge-51977f9b`)

Execute this 4-step reproducible review workflow on `/input/case.json`, `/input/task.md`, and local bibliographic corpora (`.json`, `.csv`, `.tsv`, `.bib`, `.ris`, `.pdf`). Work under `/app/work`, deliver `/app/output/result.json` (preserving `case_id` and `output_contract`), and never fabricate citations, global completeness, or unverified metrics.

## Core Guarantees / 核心准则
1. **Strict PRISMA Conservation**: Maintain `identified_raw - duplicates_removed == screened_title_abstract`, `screened_title_abstract - excluded_title_abstract == fulltext_assessed`, and `fulltext_assessed - excluded_fulltext == included_count` with zero unscreened leftovers.
2. **Structured Synthesis Matrix**: Separate `quantitative_result`, `qualitative_theme`, `study_design`, `sample_size`, and `outcome_direction` per included study.
3. **Contradiction & Heterogeneity Detection**: Explicitly surface conflicting directionality across studies in `conflicting_evidence[]` with design/sample context instead of smoothing over.
4. **Evidence-Grade & RoB Calibration**: Evaluate >= 2 explicit dimensions from [ie-and-rob-taxonomy.json](references/ie-and-rob-taxonomy.json), calibrate `evidence_grade` (`RCT` > `benchmark`/`cohort` > `observational` > `case_series`), and list `limitations[]`.

## Step 1 — Audit Local Corpus, Screen & Synthesize
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_systematic_review.py \
  --input-dir /input \
  --out /app/work/sr_audit.json \
  --md-out /app/work/sr_report.md
```
Inspect `observed_screening_flow`, `synthesis_matrix[]`, `conflicting_evidence[]`, `heterogeneity_summary`, and `unavailable_fulltext_ids[]`. Never claim `"100% global literature completeness"` on bounded local files.

## Step 2 — Review Queries, I/E Clauses & Bounded Gaps
Consult [sr-protocol-playbook.md](references/sr-protocol-playbook.md) and [ie-and-rob-taxonomy.json](references/ie-and-rob-taxonomy.json). Optionally write `/app/work/sr_notes.json` to record protocol amendments or synthesis notes:

| Condition / Exception | Required Action | Strictly Forbidden |
| --- | --- | --- |
| Clean complete corpus | Keep `status="success"`, zero unscreened leftovers | Over-marking `partial` |
| Unavailable full text / paywall | Exclude with `E_UNAVAILABLE_FULLTEXT`, set `partial` | Silently dropping record |
| Scanned PDF (no text layer) | Flag `needs_ocr: true` in `pdf_previews` & `uncertainties` | Fabricating OCR text |
| Conflicting outcomes across studies | Populate `conflicting_evidence[]` with design/sample context | Smoothing over contradictions |
| Missing quantitative metrics | Emit `cannot_determine` claim & `research_gaps[]` | Fabricating effect sizes |
| Local snapshot boundary | Label `corpus_boundary="local_bounded_sources"` | Claiming global completeness |

## Step 3 — Assemble `/app/output/result.json` & Report
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_sr_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/sr_audit.json \
  --out-dir /app/output
```
Populates `case_id`, `status`, `status_reason`, `result` (including `synthesis_matrix` and `conflicting_evidence`), grounded `evidence[]`, `uncertainties[]`, and every `output_contract` path/field. See [output-schema.json](references/output-schema.json).

## Step 4 — Deterministic 10-Point Validation
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_sr_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/sr_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Critical gates (`exit 1`)**: `case_id` mismatch, broken PRISMA conservation, missing `violated_clause_id` on exclusions, < 2 RoB dimensions, claim citing excluded IDs, ungrounded `verbatim_excerpt`, placeholders (`TODO`/`TBD`), or global completeness overclaims.
- **Advisory (`exit 0`)**: optional `output_contract` fields recorded in `warnings`.

## Output Deliverables & Traceability
- `/app/output/result.json`: `case_id`, `status`, `status_reason`, `result` (`question_decomposition`, `search_strategy`, `ie_criteria`, `screening_flow`, `excluded_records`, `included_studies`, `synthesis_matrix`, `conflicting_evidence`, `research_gaps`), `evidence[]`, `uncertainties[]`.
- `/app/output/sr_report.md`: human-readable PRISMA summary and synthesis matrix.
- **References**: [sr-protocol-playbook.md](references/sr-protocol-playbook.md) | [ie-and-rob-taxonomy.json](references/ie-and-rob-taxonomy.json) | [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
