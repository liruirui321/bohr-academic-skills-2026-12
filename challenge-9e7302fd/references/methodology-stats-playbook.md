# Research Methodology & Statistical Review Playbook (`challenge-9e7302fd`, v2.0.0)

## 1. Five Methodological & Statistical Dimensions

| Dimension | Key Audit Questions | Typical `methodological_error` (`factual_error`) | Typical `not_reported` (`insufficient_evidence`) |
| --- | --- | --- | --- |
| `study_design` | Design fits causal/associative claim? Randomization, allocation concealment, blinding, control adequacy, confounder & bias control? | Observational/cross-sectional study claims causal efficacy; historical control mismatch; immortal-time bias | Randomization sequence method, allocation concealment, or assessor blinding not stated |
| `variable_definition` | Exposure, outcome, covariates, cutoffs, units, missing-data & model match? Data leakage / batch confounding? | Binary/survival outcome modeled with OLS; pre-split normalization/SMOTE/feature selection leakage; patient overlap across train/test splits; batch confounding | Missing-data mechanism/proportion or dichotomization cutoff justification omitted |
| `statistical_methods` | Independence/pairing/clustering, pseudoreplication, multiplicity (Bonferroni/Holm/FDR), skewness, sensitivity? | Independent t-test on paired pre-post data; technical/cell/ROI replicates treated as independent `n` (pseudoreplication); uncorrected confirmatory multiplicity; p-hacking spin (`p=0.06` claimed effective) | Normality check or multiplicity strategy unstated for secondary outcomes |
| `sample_size_power` | A priori power basis (effect size source, alpha, 1-beta), enrolled vs analyzed N reconciliation, attrition/ITT/PP? | Analyzed N contradicts Table 1 sum or Methods N without attrition explanation | A priori power/effect-size assumption not reported |
| `result_reporting` | Effect size + 95% CI, exact p, `t(df)`/`F` vs N, Table/Text/CSV recalculation consistency, CONSORT/STROBE? | Point estimate outside 95% CI; CI/p-value contradiction; `k/n` % arithmetic mismatch; `t(df) >= N`; recalculated CSV/table stats contradict text | Only `p < 0.05` threshold reported without exact p, 95% CI, or test statistic |

---

## 2. Mandatory 6-Facet + 5-Dimension Coverage
`result.facet_coverage` must cover:
- **6 General Facets**: `factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`
- **5 Methodological Dimensions**: `study_design`, `variable_definition`, `statistical_methods`, `sample_size_power`, `result_reporting`

---

## 3. Attribution & Control Hygiene (Preventing False Positives)
- Do NOT flag **cited third-party viewpoints** (`Smith (2020) argued...`), **negative/sham/placebo controls**, or **explicitly labeled exploratory/hypothesis-generating subgroup analyses** as author self-contradictions or confirmatory multiplicity errors.
- Do NOT flag **non-parametric** tests (Mann-Whitney / Wilcoxon / Kruskal-Wallis) on skewed data as defective.
- Separate **`not_reported`** (`insufficient_evidence`) from **`methodological_error` / `reporting_contradiction`** (`factual_error`).

---

## 4. Severity Calibration & Remediation Recipes
- `critical`: Invalidates primary inference (pseudoreplication or train-test patient leakage driving primary claim, CI/p or CSV recalculation contradiction on primary endpoint, wrong test violating independence on primary outcome).
- `major`: Uncorrected multiplicity on co-primary endpoints, unadjusted major confounder in causal claim, batch confounding, missing primary effect size/CI, substantial unexplained attrition.
- `minor`: Secondary-outcome reporting omission (missing exact p when CI given), minor rounding discrepancy (`<=0.2%`).
- `info`: Verified passed check or non-blocking advisory improvement (never mark `critical`).
