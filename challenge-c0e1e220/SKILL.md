---
name: statistical-analysis-interpreter
version: 1.0.0
description: >-
  Reproducible assumption-checked statistical analysis and interpretation skill (challenge-c0e1e220).
  Profiles CSV/TSV/JSON/SQLite tables and data dictionaries, audits missingness, sentinels,
  duplicates, zero-variance columns, and unit semantics before computation, runs normality and
  Brown-Forsythe/Levene variance checks to route between parametric and non-parametric tests
  (Welch t, Mann-Whitney U, ANOVA, Kruskal-Wallis, Pearson/Spearman), applies Holm/BH-FDR
  multiple-comparison correction, computes matched effect sizes with 95% CIs, and guards
  against p-value overclaims and numeric parity drift.
---

# Statistical Analysis & Result Interpreter (`challenge-c0e1e220`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied CSV/TSV/JSON/SQLite databases and data dictionaries). Work under `/app/work`, write final deliverables to `/app/output/result.json` (plus reproducible analysis script if needed), and never coerce missing sentinels (`NA`, `ND`, `-999`) to `0` or misapply parametric tests without checking assumptions.

---

## Step 1 — Inventory Data Dictionaries, Units, Missingness & Duplicates

Run the zero-dependency statistical profiler & engine first (supports CSV/TSV/JSON and SQLite `.db`/`.sqlite`):
```bash
python3 -B /skills/weekly-skill/scripts/run_stats_pipeline.py \
  --input-dir /input \
  --out /app/work/stats_analysis.json \
  --md-out /app/work/stats_report.md
```
Confirm from `/app/work/stats_analysis.json`:
- `case_id`, `output_contract`, SQLite/CSV table schemas, and field units from any data dictionary (flag missing units as `"unit_not_reported"`, never guess `mg` vs `μg`).
- Exact counts of missing values (`raw_rows`, `valid_n`, `missing_count`), sentinel replacements prevented (never turn `NA`/`-999` into `0`), exact duplicate records, IQR outliers, and zero-variance columns.

---

## Step 2 — Audit Assumptions Before Choosing Statistical Tests

Follow [statistical-decision-tree.md](references/statistical-decision-tree.md) and [test-selection-rules.json](references/test-selection-rules.json):
- **Normality Check**: Shapiro-Wilk (when `scipy` available and `3 <= n <= 5000`) or Jarque-Bera / skewness-kurtosis check per group.
- **Homogeneity of Variance**: Levene / Brown-Forsythe test across groups.
- **Design-Matched Routing**:
  - `k == 2` independent groups: Student's `t` (normal + equal variance), Welch's `t` (normal + unequal variance), or Mann-Whitney `U` (non-normal or small skewed sample).
  - `k >= 3` independent groups: One-way ANOVA (normal + equal variance) or Kruskal-Wallis `H` (non-normal / unequal variance). **Never** collapse `k >= 3` groups into an unadjusted two-sample `t`-test.
  - Bivariate continuous pairs: Pearson `r` (bivariate normal / linear) or Spearman `rho` (monotonic / skewed / outliers).
- **Multiple Comparisons**: Whenever `m >= 2` hypothesis tests or pairwise post-hoc comparisons are evaluated, apply Holm-Bonferroni (`adjusted_p_value`) or Benjamini-Hochberg FDR and report both raw `p_value` and `adjusted_p_value`.

---

## Step 3 — Compute Effect Sizes, Confidence Intervals & Guard Edge Cases

Every inferential test entry MUST include:
- `test_name`, `assumptions_checked` (`normality_ok`, `homoscedasticity_ok`, `assumptions_notes`), `statistic`, `df`, `p_value`, `adjusted_p_value` (when `m >= 2`), `effect_size` (`metric`, `value`, `direction`, `ci_95`), and `confidence_interval` (`estimate`, `ci_95_low`, `ci_95_high`, `interpretation_note`).
- **Edge-case guards**:
  - If group `n < 3` or within-group variance `== 0`, do NOT run a division-by-zero `t`/ANOVA test—record `test_status: "cannot_compute"` and log the exact reason in `uncertainties`.
  - Never interpret a `95% CI` for a mean or difference as the range of individual observations.

---

## Step 4 — Write Balanced Scientific Interpretation & Assemble `/app/output/result.json`

Assemble `/app/output/result.json` with:
- `case_id`, all `output_contract` fields, `status` (`"success" | "partial" | "cannot_determine" | "failed"`), `status_reason`.
- `result`: `data_hygiene_summary`, `descriptive_statistics`, `inferential_tests`, `interpretation_summary` (distinguishing statistical significance from practical effect magnitude, explicitly stating limitations; **never** claim `"p < 0.05 proves efficacy"` or causality from observational data), and `reproducibility` (`python_version`, `package_versions`, `seed`).
- `evidence[]`: verbatim excerpts grounded in `/input` files/schemas.
- `uncertainties[]`: missing units, small `n`, violated assumptions, excluded duplicates/outliers, or zero-variance warnings.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_stats_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/stats_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (numerical mismatch against `stats_analysis.json`, missing assumption checks, `k >= 3` misrouted to two-sample `t`-test, unadjusted multi-test `p`-values, missing effect size/CI, `"proves"` overclaim, ungrounded excerpt, or placeholder text) until exit code `0`.
