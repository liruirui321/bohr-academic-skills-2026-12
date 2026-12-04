# Research Methodology & Statistical Review Playbook (`challenge-9e7302fd`)

## 1. Five Methodological & Statistical Dimensions

| Dimension | Key Audit Questions | Typical `methodological_error` (`factual_error`) | Typical `not_reported` (`insufficient_evidence`) |
| --- | --- | --- | --- |
| `study_design` | Design fits causal/associative claim? Control, randomization, blinding, bias control? | Observational/cross-sectional study claims causal intervention efficacy; non-comparable control group | Randomization sequence or blinding status not stated |
| `variable_definition` | Exposure, outcome, covariates, cutoffs, units, missing-data & model match? | Binary outcome modeled with linear OLS without justification; cutoff changed between Methods and Results | Missing-data mechanism/proportion or cutoff justification omitted |
| `statistical_methods` | Assumptions (normality/independence), pairing, clustering, multiple testing, sensitivity? | Independent t-test applied to paired/repeated measures; pseudoreplication; uncorrected 20-endpoint testing claimed confirmatory | Normality check or multiplicity strategy unstated for secondary outcomes |
| `sample_size_power` | Power calculation basis, effect size source, alpha, 1-beta, enrolled vs analyzed N? | Analyzed N contradicts Table 1 sum without attrition explanation | A priori power/effect-size assumption not reported |
| `result_reporting` | Effect size + 95% CI, exact p-values, df, Table/Text consistency, CONSORT/STROBE? | Point estimate outside 95% CI; ratio 95% CI crosses 1.0 with `p < 0.05`; `k/n` percentage arithmetic mismatch; `t(df)` conflicts with `N` | Only `p < 0.05` threshold reported without exact p or 95% CI |

---

## 2. Mandatory 6-Facet Mapping
All outputs must explicitly populate `facet_coverage` for BOTH:
- **6 General Facets**: `factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`
- **5 Methodological Dimensions**: `study_design`, `variable_definition`, `statistical_methods`, `sample_size_power`, `result_reporting`

---

## 3. Guarding Against False Positives
- Do NOT flag an **exploratory / hypothesis-generating** subgroup analysis as a fatal multiple-testing error if the authors explicitly label it exploratory and restrict confirmatory claims.
- Do NOT flag **non-parametric** tests (Mann-Whitney / Wilcoxon / Kruskal-Wallis) on skewed data as defective—that is an appropriate choice.
- Distinguish **`not_reported`** (missing disclosure -> `insufficient_evidence`) from **`methodological_error`** (wrong test / mathematical contradiction -> `factual_error`).

---

## 4. Severity Calibration
- `critical`: Invalidates primary statistical inference (pseudoreplication driving primary claim, CI/p contradiction on primary outcome, wrong model violating independence on primary endpoint).
- `major`: Uncorrected multiplicity on primary/co-primary endpoints, substantial unexplained attrition, missing primary effect size/CI, unadjusted major confounder in observational causal claim.
- `minor`: Secondary-outcome reporting omission (exact p missing when effect size+CI given), minor table rounding discrepancy (`<=0.2%`).
- `info`: Advisory methodological enhancement (e.g., adding a supplementary sensitivity analysis when main results already hold).
