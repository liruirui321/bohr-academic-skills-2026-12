---
name: statistical-analysis-interpreter
version: 2.0.0
description: >-
  Bilingual (CN+EN) assumption-checked statistical analysis and interpretation skill (challenge-c0e1e220).
  Auto-discovers CSV/TSV/JSON/SQLite tables and data dictionaries, audits units, sentinels (-999/NA/ND/<LOD),
  exact duplicates, IQR outliers, and zero-variance columns, runs exact pure-stdlib betainc/t/F/chi2 p-values
  and t_crit 95% CIs, routes 2-group, k>=3 omnibus + Holm post-hoc, Pearson/Spearman correlation, and
  Chi-square + Cramer's V tests, and validates deliverables via a non-deadlocking validator.
---

# 统计分析与结果解读 | Statistical Analysis & Result Interpreter (`challenge-c0e1e220` v2.0.0)

本 Skill 面向科研表格与数据库统计分析，严格防止七类常见失误：**缺失值误作 0、异常值未识别、重复记录未去重、多组误用两样本 t 检验、跳过正态/方差齐性假设、只有 p 值缺效应量与 CI、数据库字段单位与口径缺失**。

Work under `/app/work` (or `./work` locally) and write final deliverables to `/app/output/result.json` (or `./output/result.json`) plus every path/field required by `/input/case.json`'s `output_contract`.

---

## Step 1 — Inventory Data, Units, Sentinels & Duplicates (盘点数据字典、单位与脏数据)

Run the deterministic profiling and statistical engine once (auto-discovers `/input`, `/app/input`, `./input`, or `.`, and works even when `case.json` is absent):

```bash
python3 -B /skills/weekly-skill/scripts/run_stats_pipeline.py \
  --out /app/work/stats_analysis.json \
  --md-out /app/work/stats_report.md
```

*(Pass `--input-dir` / `--case-json` / `--out-dir` explicitly if your inputs live outside standard paths.)*

Verify from `stats_analysis.json`:
1. **Case & Schema**: Record `case_id`, `output_contract`, SQLite table schemas, and all `.csv`/`.tsv`/`.json`/`.sqlite` sources.
2. **Units (口径与单位)**: Read parsed units from `.md`/`.txt`/`.json`/`.csv` data dictionaries. If a column unit is missing, mark `"unit_not_reported"` — **never guess** `mg` vs `μg`.
3. **Data Hygiene (数据清洗留痕)**:
   - Never coerce sentinels (`""`, `NA`, `ND`, `<LOD`, `-999`, `-9999`) to `0`. Keep `raw_rows`, `exact_duplicates_removed`, `analytic_rows`, `missing_count`, and `sentinel_counts_by_column`.
   - Inspect `iqr_outlier_count` (`[Q1 - 1.5*IQR, Q3 + 1.5*IQR]`) and `zero_variance_columns` before modeling.

---

## Step 2 — Check Assumptions & Route Matched Tests (假设检验与方法路由)

Follow [statistical-decision-tree.md](references/statistical-decision-tree.md) and [test-selection-rules.json](references/test-selection-rules.json). The engine uses exact pure-stdlib `betainc` / `gammaincc` (6+ digit accuracy even without `scipy`):

| Design (设计类型) | Assumption Check (前提检验) | Selected Test (选用检验) | Effect Size & CI (效应量与区间) |
| --- | --- | --- | --- |
| `k == 2` independent | Normal + equal variance | Student's `t`-test | Hedges' `g` + exact `t_crit` 95% CI |
| `k == 2` independent | Normal + unequal variance | Welch's `t`-test | Hedges' `g` + exact `t_crit` 95% CI |
| `k == 2` independent | Non-normal or small skewed `n` | Mann-Whitney `U` | Rank-biserial `r` + 95% CI |
| `k >= 3` independent | Normal + equal variance | One-way ANOVA (`F`) | `eta_squared` + grand mean 95% CI |
| `k >= 3` independent | Non-normal or unequal variance | Kruskal-Wallis `H` | `epsilon_squared` + grand mean 95% CI |
| `k >= 3` with `p < 0.05` | Post-hoc pairwise (`norm_ok`) | Holm-adjusted Welch `t` / Mann-Whitney `U` | Pairwise `adjusted_p_value` + effect size |
| 2 numeric columns | Bivariate normal & low outliers (`<=5%`) | Pearson `r` (else Spearman `rho`) | `r`, `R^2`, Fisher-z 95% CI, exact `p` |
| 2 categorical columns | Contingency table (`r>=2, c>=2`) | Chi-square (flag expected `< 5`) | Cramér's `V` + 95% interval |

**Hard Guardrails (硬性红线)**:
- **Never** collapse `k >= 3` groups into an unadjusted two-sample `t`-test.
- **Multiple Comparisons**: Whenever `m >= 2` tests or post-hoc pairs run, report both raw `p_value` and Holm-Bonferroni `adjusted_p_value`.
- **Degenerate Cases**: If `n < 3` or within-group variance `== 0`, skip computation (`cannot_compute`) and document in `uncertainties[]`.

---

## Step 3 — Assemble `/app/output/result.json` & Balanced Interpretation (交付结果与克制解读)

Write `/app/output/result.json` (plus any extra files listed in `case.json`'s `output_contract`, such as reports or charts):

```json
{
  "case_id": "<from case.json or omit/empty if absent>",
  "status": "success | partial | cannot_determine | failed",
  "status_reason": "<concise summary of data hygiene, tests run, and limits>",
  "result": {
    "data_hygiene_summary": {},
    "descriptive_statistics": [],
    "inferential_tests": [],
    "interpretation_summary": {},
    "reproducibility": {}
  },
  "evidence": [
    {"element_id": "EV1", "source_document_id": "<file>", "locator": "<table/line>", "verbatim_excerpt": "<exact snippet>"}
  ],
  "uncertainties": [
    {"issue_type": "<sentinel_excluded|unit_not_reported|assumption_violated|outlier_present>", "description": "<details>"}
  ]
}
```

**Interpretation Discipline (结果解读纪律)**:
1. Distinguish **statistical significance** (`p` / `adjusted_p_value`) from **practical magnitude** (effect size + 95% CI width).
2. **Never** write `"p < 0.05 proves efficacy"`, `"证明有效"`, or `"证实因果"`; observational data supports association only.
3. **Never** misinterpret a 95% CI for a mean or difference as the spread of individual subjects.
4. Keep numbers strictly consistent with `stats_analysis.json`, ground every `verbatim_excerpt` in `/input` or `stats_analysis.json`, and leave zero placeholders (`TODO`/`TBD`/`FIXME`).

---

## Step 4 — Single-Pass Non-Blocking Validation (单次校验与快速交付)

Run the non-deadlocking validator once after assembling `/app/output/result.json`:

```bash
python3 -B /skills/weekly-skill/scripts/validate_stats_output.py \
  --analysis-json /app/work/stats_analysis.json \
  --out /app/work/validation_report.json
```

- **Exit 1 (`critical_errors` non-empty)**: Only triggers on missing/invalid `result.json`, empty `result` or missing/empty `output_contract` deliverable, `case_id` mismatch (when `case.json` specifies one), or unreplaced placeholders (`TODO`/`TBD`/`FIXME`). Fix those immediately and re-run once.
- **Exit 0 (`warnings[]` advisory)**: Reports statistical integrity, parity, overclaim, or grounding advisories without trapping the agent in retry loops. Address clear warnings if time permits, then finish cleanly.
