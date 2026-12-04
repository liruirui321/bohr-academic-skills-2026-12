---
name: methodology-stats-reviewer
version: 1.0.0
description: >-
  Source-bound research methodology and statistical review skill
  (challenge-9e7302fd). Audits study design, variable definitions, statistical
  methods/assumptions, sample size/power, and result reporting across the 6
  required facets; runs deterministic CI/p-value/percentage math checks;
  separates not_reported from methodological_error; calibrates severity with
  explicit rationale; and enforces verbatim source grounding.
---

# Research Methodology & Statistical Review Protocol (`challenge-9e7302fd`)

Follow this 4-step workflow for every case (`/input/case.json`, `/input/task.md`, and raw materials such as `.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.json`). Deliver an itemized, author-actionable review checklist in `/app/output/result.json` (plus optional `/app/output/review_report.md`). Never fabricate missing statistics, p-values, or unreadable PDF text.

---

## Step 1 — Deterministic Extraction & Statistical Math Pre-Flight

Run the zero-dependency inspector into `/app/work/inspection.json` and `/app/work/source_index.json`:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_methodology_stats.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json
```
Review `inspection.json` carefully:
- Lock `case_id`, `output_contract`, and file extraction status (`scanned_pages`, `extraction_warnings`). If statistical tables or PDF pages are unreadable/missing, record them in `uncertainties` and `unchecked_items`—never invent numbers.
- Inspect automated methodological cues:
  - `design_cues`: study design type, control/blinding/randomization indicators.
  - `variable_and_missing_cues`: cutoffs, unit conversions, missing-data handling (`complete-case`, `LOCF`, `imputation`).
  - `stat_method_cues`: tests, repeated-measures/clustering keywords, multiple-comparison corrections.
  - `power_sample_cues`: sample size calculation parameters (`alpha`, `power`, effect size), dropout/ITT/PP notes.
  - `math_consistency_alerts`: deterministic flags where a reported point estimate lies outside its own 95% CI, a ratio 95% CI spans `1.0` while claiming `p < 0.05`, or reported `k/n (pct%)` mismatches arithmetic.

---

## Step 2 — Five Methodological Dimensions & Six General Facets

Evaluate **all 5 methodological dimensions** AND **all 6 general review facets** (`factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`):

1. **`study_design` (`method_design`)**: Does the design answer the research question? Are control groups, randomization/blinding, confounding control, and primary endpoints properly established and pre-specified?
2. **`variable_definition` (`method_design`)**: Are exposure, outcome, covariates, cutoffs, units, and missing-data rules consistent between Methods and Results? Does variable type match the chosen statistical model (e.g., avoid OLS on binary/survival outcomes without justification)?
3. **`statistical_methods` (`method_design` / `statistical_reporting`)**: Do tests match data distribution, independence/pairing/clustering structure, multiple comparisons (`Bonferroni`/`FDR`/`Holm`), interaction checks, and sensitivity analyses?
4. **`sample_size_power` (`method_design` / `statistical_reporting`)**: Are power assumptions (effect size source, `alpha`, `1-beta`) reported and coherent with actual enrolled/analyzed `N` and attrition?
5. **`result_reporting` (`statistical_reporting` / `factual_verification`)**: Are effect sizes + 95% CIs, exact p-values, test statistics + degrees of freedom, and Table/Figure/Text numbers mutually consistent and aligned with reporting standards (`CONSORT`/`STROBE`/`PRISMA`/`ARRIVE`)?
6. **Cross-cutting checks**: `citation_support`, `argument_chain` (e.g., overclaiming beyond statistical evidence), and `academic_norms` (ethics/IRB, data/code/statistical script availability, COI).

---

## Step 3 — Separate `not_reported` vs `methodological_error` & Calibrate Severity

Every item in `result.findings` MUST include:
- **Exact Locator**: `file`, `section`, `page` (if `.pdf`), `paragraph`/`table`, and `locator_string`.
- **Verbatim Quote**: `source_quote` copied strictly from `/app/work/source_index.json`.
- **Gap Classification (`reporting_gap_type`)**:
  - `not_reported` (pairs with `category: "insufficient_evidence"`): paper omitted a required parameter (e.g., alpha/power, missing-data strategy, exact p-value) — **DO NOT label omission as a mathematical error (`factual_error`)**.
  - `methodological_error` / `reporting_contradiction` (pairs with `category: "factual_error"`): verified wrong test (e.g., unpaired test on paired data, pseudoreplication), CI/p-value contradiction, point estimate outside CI, or table/text numeric mismatch.
  - `compliance_issue`: missing guideline/ethics/COI/registration disclosure.
  - `advisory` (`acceptable_with_caveat`): valid practice that could be strengthened (NEVER mark `critical`, and do NOT flag acceptable methods as fatal errors).
- **Calibrated Severity (`critical` | `major` | `minor` | `info`)**: justify why via `severity_rationale` (impact on primary conclusion, validity/bias, or reproducibility—never label everything `major` or `critical`).
- **Actionable Recommendation**: name the exact section/table/model and concrete fix (e.g., "Replace independent t-test in Methods para 2 with paired t-test or mixed-effects model accounting for subject ID...").

Write `/app/output/result.json` with `case_id`, `result`, `evidence`, `status`, `uncertainties`, `changes`, and all `output_contract` fields.

---

## Step 4 — Deterministic Math, Grounding & Contract Audit

Run the auditor until exit code `0`:
```bash
python3 -B /skills/weekly-skill/scripts/audit_methodology_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Resolve any non-zero error (`MISSING_DIMENSION_COVERAGE`, `QUOTE_NOT_FOUND_IN_SOURCE`, `SWAPPED_METRIC`, `NOT_REPORTED_MISLABELED_AS_ERROR`, `VAGUE_OR_EMPTY_RECOMMENDATION`, `ADVISORY_CANNOT_BE_CRITICAL`) before completing.

For detailed statistical rubrics and calibration rules, see [methodology-stats-playbook.md](references/methodology-stats-playbook.md).
