# Statistical Decision Tree & Interpretation Rules (`challenge-c0e1e220`)

## 1. Pre-Test Hygiene Checklist
1. Never coerce sentinel strings (`NA`, `ND`, `<LOD`, `-999`, `""`) to `0` or impute silently.
2. Deduplicate exact duplicate records and flag key-level near-duplicates before computing `n`.
3. Separate raw row count, excluded duplicate/missing count, and final analytic `n` (`n + missing_count == analytic_rows`).
4. Preserve column units verbatim from the data dictionary or SQLite schema; if absent, mark `"unit_not_reported"`.

## 2. Assumption Checks & Test Selection

| Design | Normality & Variance | Selected Test | Matched Effect Size |
| --- | --- | --- | --- |
| 2 independent groups | Normal + equal variance | Student's `t`-test | Hedges' `g` / Cohen's `d` + 95% CI |
| 2 independent groups | Normal + unequal variance | Welch's `t`-test | Hedges' `g` (unpooled) + 95% CI |
| 2 independent groups | Non-normal or small skewed `n` | Mann-Whitney `U` test | Rank-biserial `r` (`1 - 2U/(n1*n2)`) |
| `>= 3` independent groups | Normal + equal variance | One-way ANOVA (`F`) | `eta_squared` / `omega_squared` |
| `>= 3` independent groups | Non-normal or unequal variance | Kruskal-Wallis `H` test | `epsilon_squared` (`(H - k + 1)/(N - k)`) |
| 2 continuous variables | Bivariate normal, linear | Pearson `r` | `r` & `r^2` + Fisher-z 95% CI |
| 2 continuous variables | Skewed / monotonic / outliers | Spearman `rho` | `rho` + 95% CI |
| 2 categorical variables | Expected counts `>= 5` (`<5` -> Fisher) | Chi-square / Fisher's exact | Cramér's `V` |

## 3. Multiple Testing & Interpretation Rules
- Whenever `m >= 2` hypotheses or post-hoc pairs are tested, compute Holm-Bonferroni (`p_adj_i = min(1, max_{j<=i} (m - j + 1) * p_(j))`) or Benjamini-Hochberg FDR.
- **Forbidden claims**: Never state `"p < 0.05 proves efficacy"` or `"p > 0.05 proves no difference exists"`. State the point estimate, direction, effect size, 95% CI width, and practical/scientific context.
- **CI discipline**: A 95% CI bounds the plausible population parameter under model assumptions—not the spread of individual subjects.
