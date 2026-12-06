---
name: statistical-analysis-interpreter
version: 1.1.0
description: >-
  Reproducible assumption-checked statistical analysis and interpretation skill (challenge-c0e1e220).
  Profiles CSV/TSV/JSON/SQLite schemas and data dictionaries with explicit database_field_audit
  (units, dtypes, null counts), audits sentinels (-999/NA/ND), duplicates, and zero-variance
  columns, routes paired, 2-group, k>=3 multi-group (plus Holm post-hoc), and bivariate designs
  via normality/Brown-Forsythe checks, delivers cleaned CSV, diagnostic figure, reproducible script,
  and result.json with effect sizes, 95% CIs, and calibrated per-conclusion caveats.
---

# Statistical Analysis & Result Interpreter (`challenge-c0e1e220`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied CSV/TSV/JSON/SQLite databases and data dictionaries). Work under `/app/work`, deliver **all 4 required outputs** under `/app/output` (`result.json`, `cleaned_table.csv`, diagnostic figure `.svg`/`.png`, and reproducible analysis script), and never coerce sentinels (`NA`, `ND`, `-999`) to `0`.

---

## Step 1 — Audit Schemas, Database Field Semantics, Sentinels & Duplicates

Run the zero-dependency statistical engine first (supports CSV/TSV/JSON and SQLite `.db`/`.sqlite`):
```bash
python3 -B /skills/weekly-skill/scripts/run_stats_pipeline.py \
  --input-dir /input \
  --out /app/work/stats_analysis.json \
  --md-out /app/work/stats_report.md \
  --cleaned-csv-out /app/output/cleaned_table.csv \
  --plot-out /app/output/diagnostic_plot.svg
```
Confirm from `/app/work/stats_analysis.json`:
- `case_id`, `output_contract`, and `database_field_audit[]` listing every field's `declared_unit`, `dtype`, `null_count`, `zero_variance`, and `unit_source` (dict or `"unit_not_reported"`—never guess `mg` vs `μg`).
- Exact accounting of `raw_rows`, `exact_duplicates_removed`, `analytic_rows`, sentinel `NA` counts (never turned into `0`), and IQR outliers.

---

## Step 2 — Check Assumptions & Route Design-Matched Tests (Including Paired & Post-Hoc)

Follow [statistical-decision-tree.md](references/statistical-decision-tree.md) and [test-selection-rules.json](references/test-selection-rules.json):
- **Normality & Homoscedasticity**: Shapiro-Wilk (or Jarque-Bera) per group and Brown-Forsythe/Levene test (`median`-centered).
- **Design-Matched Routing**:
  - `paired == True` (pre/post or matched subject ID): Paired `t`-test (difference scores normal) or Wilcoxon signed-rank test; log `design: "paired"` and pairing key.
  - `k == 2` independent groups: Student's `t` (normal + equal var), Welch's `t` (normal + unequal var), or Mann-Whitney `U` (non-normal).
  - `k >= 3` independent groups: One-way ANOVA or Kruskal-Wallis `H` PLUS pairwise post-hoc comparisons (`Welch t` or `Mann-Whitney U`) with Holm-Bonferroni `adjusted_p_value`. Never collapse `k >= 3` into an unadjusted `t`-test.
  - Bivariate continuous pairs: Pearson `r` or Spearman `rho`.
- **Multiple Comparisons**: Whenever `m >= 2` hypotheses or post-hoc pairs are tested, apply Holm-Bonferroni or BH-FDR and report both raw and adjusted `p`-values.

---

## Step 3 — Effect Sizes, 95% CIs, Edge Guards & Diagnostic Outputs

- Every test entry MUST include `test_name`, `assumptions_checked` (`normality_ok`, `homoscedasticity_ok`), `statistic`, `df`, `p_value`, `adjusted_p_value` (if `m >= 2`), `post_hoc_comparisons[]` (when `k >= 3`), `effect_size` (`metric`, `value`, `direction`, `ci_95`), and `confidence_interval` (`estimate`, `ci_95_low`, `ci_95_high`, `interpretation_note`).
- If `n < 3` or within-group variance `== 0`, record `test_status: "cannot_compute"`, suggest a descriptive/exact alternative, and log to `uncertainties`.
- Verify `/app/output/cleaned_table.csv` (deduped, sentinels as blank NA) and companion diagnostic figure exist and reflect final analytic `valid_n`.

---

## Step 4 — Write Calibrated Per-Conclusion Interpretation & `/app/output/result.json`

Assemble `/app/output/result.json` containing:
- `case_id`, all `output_contract` fields, `status` (`"success" | "partial" | "cannot_determine" | "failed"`), `status_reason`.
- `result`: `database_field_audit`, `data_hygiene_summary`, `descriptive_statistics`, `inferential_tests`, `interpretation_summary` (`per_conclusion[]`: `{claim, evidence_stat, effect_size_ci, practical_significance_note, caveats[], human_review_required}`; distinguish statistical significance from practical importance and never claim `"proves"`/`"证明有效"`), and `reproducibility` (`script_path`, `python_version`, `package_versions`, `seed`).
- `evidence[]` (verbatim excerpts grounded in `/input`) and `uncertainties[]` (missing units, small `n`, violated assumptions, outliers, zero variance).

---

## Step 5 — Run Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_stats_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/stats_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (numeric parity drift, `cleaned_table.csv` row mismatch, missing assumption checks, `k >= 3` missing post-hoc or misrouted to `t`-test, unadjusted multi-test `p`-values, missing CI/effect size, overclaim wording, ungrounded excerpt, or placeholder text) until exit code `0`.
