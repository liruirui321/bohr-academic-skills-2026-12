---
name: systematic-search-screening-auditor
version: 1.0.0
description: >-
  Source-bound systematic literature search, deduplication, and PRISMA-closed screening
  skill (challenge-5b90f5e9). Freezes versioned inclusion/exclusion criteria, deduplicates
  multi-database exports and preprint-journal pairs with explicit merge evidence, performs
  all-record title/abstract screening with structured reason codes and verbatim supporting
  excerpts, tracks dual-reviewer conflicts and arbitration without masking disagreement,
  and guarantees end-to-end PRISMA count conservation without fabricating live recall or
  human sign-off.
---

# Systematic Search & Inclusion/Exclusion Screening Auditor (`challenge-5b90f5e9`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied query exports, paper records, PDFs, or synthetic dual-reviewer fixtures). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate live database recall or unperformed human review.

---

## Step 1 — Inventory Protocol, Criteria Version & Exports

Run the zero-dependency screening auditor first:
```bash
python3 -B /skills/weekly-skill/scripts/audit_screening.py \
  --input-dir /input \
  --out /app/work/screening_audit.json \
  --md-out /app/work/screening_report.md
```
Confirm from `/app/work/screening_audit.json`:
- `case_id`, `output_contract`, research question, explicit `criteria_version` (PICO/PECOS facets, date/language filters), and database query parameters.
- All local records, synthetic duplicate exports, or conflicting-opinion input fixtures (treat fixtures strictly as inputs to audit, never as expected answers).
- Finite-snapshot boundary: record `live_database_recall: "not_claimed_finite_snapshot"`.

---

## Step 2 — Deduplicate Records with Explicit Merge Evidence

1. Normalize `doi`, `pmid`, `pmcid`, `arxiv_id`, and fallback key `(norm_title, first_author_surname, year)`.
2. Merge exact duplicates and preprint-to-journal pairs while checking for title-similar false merges (`title_sim < 0.55` on matching ID flags `identifier_conflict` rather than merging).
3. Record every merge in `deduplication_log[]` (`kept_record_id`, `merged_record_id`, `merge_basis`, `confidence`) and enforce:
   - `raw_record_count - duplicate_removed_count == deduplicated_count`

---

## Step 3 — Screen All Records with Reason Codes & Excerpts

1. **All-record coverage**: every record in `deduplicated_count` must appear exactly once in `screening_decisions[]` with the active `criteria_version`.
2. Assign:
   - `decision`: `include`, `exclude`, or `uncertain_needs_human_review`
   - `reason_code`: valid code from [screening-taxonomy.json](references/screening-taxonomy.json) (never vague `"irrelevant"`).
   - `supporting_excerpt`: verbatim phrase from the record's title, abstract, or PDF preview justifying the decision.
3. Enforce strict PRISMA flow conservation (`prisma_flow`):
   - `included_count + excluded_count + uncertain_count == deduplicated_count`

---

## Step 4 — Track Dual-Reviewer Conflicts & Human Confirmation Gate

1. When two reviewer opinions exist (`reviewer_a`, `reviewer_b`), preserve both raw judgments, detect `conflict_flag`, classify `conflict_type` (`inclusion_vs_exclusion`, `reason_code_mismatch`, `criteria_interpretation_drift`, `missing_abstract_ambiguity`), and record `arbitration_decision` + `arbitration_rationale` without masking disagreement via averaging.
2. Mark borderline or missing-abstract items as `uncertain_needs_human_review` and list them in `human_confirmation_queue[]`—never fabricate human sign-off.
3. Write `/app/output/result.json` matching [output-schema.json](references/output-schema.json).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/screening_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (PRISMA count imbalance, vague exclusion reason, ungrounded `verbatim_excerpt`, unrecorded reviewer conflict, fabricated human review/live recall, or placeholder text) until exit code `0`.

For screening rules, criteria drift prevention, and arbitration procedures, read [screening-playbook.md](references/screening-playbook.md).
