---
name: methodology-stats-reviewer
version: 2.1.0
description: >-
  Source-bound research methodology and statistical review skill (challenge-9e7302fd).
  Auto-discovers inputs cleanly, indexes full text with PDF hyphenation cleanup,
  audits design/controls/confounders/baseline balance, detects data leakage, batch
  effects, pseudoreplication, HARKing, p-hacking, and uncorrected multiplicity, runs
  GRIM/CI/df/exact-p/CSV checks with zero false positives on clean tables, and
  validates symmetric outputs without deadlocking.
---

# Research Methodology & Statistical Review (`challenge-9e7302fd`)

Audit source files (`case.json`, `task.md`, `.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.tsv`, `.json`) to deliver a severity-ranked checklist in `/app/output/result.json`. Never fabricate unreadable pages/statistics or replace located defects with prose summaries.

---

## Step 1 — Auto-Discovery & Statistical Pre-Flight (`< 2s`)

Both scripts auto-discover `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping implicit directories with no non-hidden files (empty `./input/.DS_Store` falls back to `./materials/`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_methodology_stats.py \
  --out /app/work/inspection.json
```

Inspect `/app/work/inspection.json` and `/app/work/source_index.json` (optional `--emit-result /app/output/result.json`):
- **Extraction Honesty**: Check `coverage_inventory` and `has_incomplete_extraction`. Unreadable/scanned pages require `status.code = "partial"` with concrete `uncertainties[]`.
- **Trap & Math Signals**: Inspect `data_leakage_and_batch_cues`, `pseudoreplication_and_multiplicity_cues`, `baseline_mismatch_cues`, `causal_overclaim_cues`, `attribution_and_control_guards`, `math_consistency_alerts` (`ESTIMATE_OUTSIDE_CI`, `CI_CROSSES_NULL_WITH_SIG_P`, `DF_SAMPLE_SIZE_MISMATCH`, `EXACT_P_VALUE_MISMATCH`, `GRIM_INCONSISTENCY`, `PERCENTAGE_ARITHMETIC_MISMATCH`), and `recalculation_checks`.

---

## Step 2 — Five Methodological Dimensions × Six General Facets

Audit **5 dimensions** and **6 general facets** (`factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`):
1. **`study_design`**: Design match, randomization, blinding, concurrent vs historical/baseline-imbalanced controls, confounders, causal overclaiming on observational data.
2. **`variable_definition`**: Coding, missing data, model-to-outcome fit, **train-test leakage** (pre-split scaling/SMOTE, subject overlap), and **batch effects**.
3. **`statistical_methods`**: Independence/clustering, **pseudoreplication**, skewness vs parametric tests, **multiplicity** (`Bonferroni`/`Holm`/`FDR`), HARKing, p-hacking spin.
4. **`sample_size_power`**: A priori `alpha`, `1-beta`, effect size, enrolled vs analyzed `N`, attrition/ITT/PP parity.
5. **`result_reporting`**: Effect sizes + 95% CIs, exact `p`, `t(df)`/`F` vs `N`, GRIM/percentage checks, ethics/IRB, data availability.

---

## Step 3 — Severity Calibration, Zero False Positives & Symmetric Contract

- **Zero False Positives**: Never flag cited third-party claims, negative/sham/placebo controls, limitations, non-parametric tests on skewed data, paired tests on paired data, FDR-adjusted comparisons, or valid clean statistical tables.
- **Gap vs Defect**: Separate `not_reported` (`insufficient_evidence`, `minor`) from verified `methodological_error` / `reporting_contradiction` (`factual_error`, `critical`/`major`). Rank `findings[]` (`critical` -> `major` -> `minor` -> `info`) with `source_document_id`, `locator`, `verbatim_excerpt`, `judgment_basis`, and concrete remediation.
- **Symmetric Keys**: Emit exact top-level keys (`case_id`, `result`, `evidence`, `status`, `uncertainties`, `changes`). Never copy `output_contract` path spec keys (`result.json`, `result_json`, `type: "path"`) or write unrequested sidecars to `/app/output`. Clean solvable cases emit `status.code = "success"` (`uncertainties = []`).

---

## Step 4 — Non-Deadlocking Deterministic Audit

Run the auditor once after writing `/app/output/result.json` (auto-discovers case, inspection, and output paths):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_methodology_output.py \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```

- **Exit `1` (`critical_errors`)**: Missing/invalid `result.json`, extra top-level keys, unrequested sidecars, `case_id` mismatch, empty `result`, or unreplaced placeholder — fix and re-run.
- **Exit `0`**: Valid (`warnings[]` are advisory).
- See [methodology-stats-playbook.md](references/methodology-stats-playbook.md) and [output-schema.json](references/output-schema.json).
