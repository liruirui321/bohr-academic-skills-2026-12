---
name: statistical-analysis-interpreter
version: 3.0.0
description: >-
  Zero-dependency reproducible statistical analysis and interpretation skill (challenge-c0e1e220).
  Profiles CSV/TSV/JSON/SQLite tables and data dictionaries, guards sentinels (-999/NA/ND),
  duplicates, and zero-variance columns, checks normality and Brown-Forsythe homoscedasticity
  before routing paired, 2-group, k>=3 multi-group (+Holm post-hoc), Pearson/Spearman, and
  Chi-square/Fisher tests using pure-Python betainc/gammaincc/erfc, reports effect sizes + 95% CIs
  with Holm-Bonferroni correction, and forbids causal or p-value overclaims.
---

# Statistical Analysis & Result Interpreter (`challenge-c0e1e220`)

Follow this 5-step protocol for `/input/case.json`, `/input/task.md`, and supplied CSV/TSV/JSON/SQLite tables and data dictionaries. Work under `/app/work`, write final deliverables strictly per `output_contract` under `/app/output/` (default `result.json` only—never emit unrequested sidecars/archives into `/app/output/`), and never coerce sentinels (`NA`, `ND`, `-999`) to `0`.

## Step 1 — Audit Schemas, Data Dictionaries, Sentinels & Duplicates

Run the zero-dependency pure-stdlib engine first:
```bash
python3 -B /skills/weekly-skill/scripts/run_stats_pipeline.py \
  --input-dir /input \
  --out /app/work/stats_analysis.json \
  --md-out /app/work/stats_report.md
```
Confirm from `/app/work/stats_analysis.json`:
- `case_id`, `output_contract`, and `database_field_audit[]` (`declared_unit`, `dtype`, `null_or_sentinel_count`, `zero_variance`). Preserve dictionary/header units verbatim; mark missing units `"unit_not_reported"`.
- Exact counts of `raw_rows`, `exact_duplicates_removed`, `analytic_rows`, `sentinel_values_detected`, and IQR outliers.

## Step 2 — Check Assumptions Before Choosing Statistical Tests

Follow [statistical-decision-tree.md](references/statistical-decision-tree.md) and [test-selection-rules.json](references/test-selection-rules.json):
- **Normality & Homoscedasticity**: Jarque-Bera + skewness/kurtosis check per group (`check_normality`) and median-centered Brown-Forsythe `F` test (`check_homoscedasticity`) BEFORE routing parametric vs non-parametric tests.
- **Design-Matched Routing**:
  - Paired design (`subject_id`/`pair_id` repeated across 2 conditions): `paired_t_test` (normal diffs) or `wilcoxon_signed_rank`.
  - `k == 2` independent: `students_t_test` (normal + equal var), `welchs_t_test` (normal + unequal var), or `mann_whitney_u` (non-normal).
  - `k >= 3` independent: `one_way_anova` or `kruskal_wallis_h` + Holm-Bonferroni `post_hoc_comparisons[]`. Never collapse `k >= 3` into a two-sample `t`-test.
  - Bivariate continuous: `pearson_r` (both normal) or `spearman_rho` (non-normal), tagged `causal_inference_allowed: false`.
  - Categorical contingency: `chi_square_independence` or `fisher_exact_2x2` (when 2x2 expected cell `< 5`).
- **Multiple Comparisons**: Apply `holm_bonferroni` (`adjusted_p_value`) whenever `m >= 2` tests run.

## Step 3 — Effect Sizes, 95% CIs & Edge-Case Guards

- Every inferential test MUST include `test_name`, `assumptions_checked`, `statistic`, `df`, `p_value`, `adjusted_p_value` (if `m >= 2`), `effect_size` (`hedges_g`, `cohens_dz`, `rank_biserial_r`, `eta_squared`/`epsilon_squared`, `r_squared`, or `cramers_v` with `ci_95`), and `confidence_interval` (`estimate`, `ci_95_low`, `ci_95_high`, `interpretation_note`).
- If `n < 3` or within-group variance `== 0`, record `test_status: "cannot_compute"` in `skipped_or_uncomputable_tests` and `uncertainties`—never divide by zero.
- Never interpret a `95% CI` for a mean or difference as the range of individual observations.

## Step 4 — Calibrated Interpretation & Assemble `/app/output/result.json`

- Keep clean solvable analyses at `status: "success"` (even after routine duplicate/sentinel hygiene); use `"partial"` only when core tests cannot compute or tables are missing/ambiguous.
- Distinguish statistical significance (`p`/`adjusted_p_value`) from practical magnitude (`effect_size`, `ci_95`). **Forbid** `"proves efficacy"`, `"proves causality"`, or causal claims from observational/correlational designs.
- Write `/app/output/result.json` with `case_id`, `status`, `status_reason`, `result` (`data_hygiene_summary`, `database_field_audit`, `descriptive_statistics`, `inferential_tests`, `interpretation_summary`, `reproducibility`), grounded `evidence[]`, and `uncertainties[]`.

## Step 5 — Run Non-Deadlocking Deterministic Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_stats_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/stats_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any fatal error (parity drift, missing assumption checks, `k >= 3` `t`-test misuse, unadjusted multi-test `p`, missing effect size/CI, overclaim, ungrounded excerpt, placeholders) until exit code `0`. Warnings never deadlock exit status.

For full assumption tables and schema contracts, consult [statistical-decision-tree.md](references/statistical-decision-tree.md), [test-selection-rules.json](references/test-selection-rules.json), and [output-schema.json](references/output-schema.json).
