---
name: methodology-stats-reviewer
version: 2.0.0
description: >-
  Source-bound research methodology and statistical review skill (challenge-9e7302fd).
  Performs full-text sentence indexing with PDF hyphenation cleanup, audits
  experimental design/controls/confounders/randomization/blinding, detects
  train-test data leakage, batch effects, pseudoreplication, p-hacking, and
  uncorrected multiplicity, runs deterministic CI/df/percentage checks plus
  pure-stdlib CSV/table recalculations, guards third-party/control/exploratory
  statements against false positives, and validates with a non-deadlocking auditor.
---

# Research Methodology & Statistical Review (`challenge-9e7302fd`)

Conduct a source-bound, sentence-grounded **Methodology & Statistical Review (研究方法与统计审查)** over `/input` (`case.json`, `task.md`, `.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.tsv`, `.json`). Deliver an itemized, severity-ranked review checklist in `/app/output/result.json` plus every file/field in `case.json`'s `output_contract`. Never substitute prose summaries for located defects or fabricate unreadable pages/statistics.

---

## Step 1 — Full-Text Indexing & Statistical Recalculation Pre-Flight (`< 2s`)

Run the zero-dependency inspector once (auto-discovers `/input`, `/app/input`, `./input`, or cwd):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_methodology_stats.py \
  --case-json /input/case.json \
  --out /app/work/inspection.json
```
Inspect `/app/work/inspection.json` and `/app/work/source_index.json` before drafting findings:
1. **Coverage & Extraction Honesty**: Check `coverage_inventory` (`total_sentences`, `truncation_applied: false`) and `has_incomplete_extraction` (`scanned_pages`). If pages/tables are unreadable, set `status.code = "partial"` and list gaps in `uncertainties` + `unchecked_items`.
2. **Design, Leakage & Pseudoreplication Cues**: Inspect `design_cues`, `causal_overclaim_cues`, `data_leakage_and_batch_cues`, `pseudoreplication_and_multiplicity_cues`, `cross_section_n_tracking`, and `attribution_and_control_guards`.
3. **Math & Programmatic Data Recalculation**: Inspect `math_consistency_alerts` (`ESTIMATE_OUTSIDE_CI`, `CI_CROSSES_NULL_WITH_SIG_P`, `DF_SAMPLE_SIZE_MISMATCH`, `PERCENTAGE_ARITHMETIC_MISMATCH`, `SKEWED_NONNEGATIVE_PARAMETRIC_FLAG`) and `recalculation_checks` (recomputed Welch/paired `t`, Fisher exact `p`, OR, train/test subject overlap, and batch confounding on any `.csv`/`.tsv` in `/input`).

---

## Step 2 — Five Methodological Dimensions × Six General Facets

Audit **all 5 dimensions** AND **all 6 general facets** (`factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`):
1. **`study_design` (`method_design`)**: Design-to-question match, randomization sequence/concealment, blinding, concurrent vs historical controls, confounder adjustment, immortal-time/selection bias, and causal overclaiming on observational data.
2. **`variable_definition` (`method_design`)**: Exposure/outcome/covariate definitions, cutoff stability, missing-data handling (`complete-case`/`LOCF`/`MI`), model-to-outcome fit (no OLS on binary/survival), **train-test data leakage** (pre-split scaling/SMOTE/feature selection, subject-level overlap), and **batch effects**.
3. **`statistical_methods` (`method_design` / `statistical_reporting`)**: Independence/pairing/clustering, **pseudoreplication** (technical/cell/ROI replicates treated as independent `n`), skewness vs parametric tests, **multiple-testing correction** (`Bonferroni`/`Holm`/`FDR`), p-hacking spin (`p=0.06` claimed effective), and sensitivity checks.
4. **`sample_size_power` (`method_design` / `statistical_reporting`)**: A priori `alpha`, `1-beta`, effect-size source, enrolled vs analyzed `N` reconciliation across sections/tables, and attrition/ITT/PP consistency.
5. **`result_reporting` (`statistical_reporting` / `factual_verification` / `citation_support` / `academic_norms`)**: Effect sizes + 95% CIs, exact `p`-values, `t(df)`/`F` vs `N`, Table/Text/CSV recalculated parity, reporting guidelines (`CONSORT`/`STROBE`/`ARRIVE`), ethics/IRB, and code/data availability.

---

## Step 3 — Separate `not_reported` vs Errors, Guard False Positives & Calibrate Severity

- **Guard False Positives**: Never flag cited third-party work, negative/sham/placebo controls, explicit limitations, non-parametric tests on skewed data, or explicitly labeled exploratory subgroup analyses as author defects.
- **Separate Gap Types**: Use `reporting_gap_type: "not_reported"` (`category: "insufficient_evidence"`) for omitted parameters; reserve `methodological_error` / `reporting_contradiction` (`category: "factual_error"`) for verified wrong tests, data leakage, pseudoreplication, or math/recalculation contradictions; use `advisory` (`severity != "critical"`) for optional improvements.
- **Severity-Ranked Defect Output**: Populate `result.findings[]` ranked by `severity` (`critical` -> `major` -> `minor` -> `info`) with `severity_rationale`, exact `location` (`file`, `section`, `page`, `paragraph`/`sentence`, `locator_string`), verbatim `source_quote`, `judgment_basis`, and concrete **remediation recipe** naming the exact section/table/model to revise. Set `status.code = "success"` on clean complete inputs (`"partial"` only when materials are missing/unreadable).

---

## Step 4 — Non-Deadlocking Deterministic Audit

Run the auditor **once** after writing `/app/output/result.json` (and any extra `output_contract` files):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_methodology_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
- **Exit `1` (`critical_errors`)**: Missing/invalid `result.json`, empty `result` or missing `output_contract` file, `case_id` mismatch, or unreplaced placeholder — fix immediately and re-run once. **Exit `0` (`warnings[]`)**: Advisory style/locator/quote/math diagnostics without retry deadlock.
- See [methodology-stats-playbook.md](references/methodology-stats-playbook.md) and [output-schema.json](references/output-schema.json).
