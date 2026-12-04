# Evidence Grading & Epistemic Calibration Playbook (`challenge-b810ef56`)

## 1. Evidence Strength Grading Rubric

| Grade | Typical Study Basis | Allowed Prose Register | Forbidden Overstatement |
| --- | --- | --- | --- |
| **High** | Well-powered RCTs, consistent multi-center replications, systematic reviews/meta-analyses with low heterogeneity | `"demonstrates"`, `"consistently reduces"`, `"meta-analyses show"` | Extrapolating beyond tested population/dose |
| **Moderate** | Single well-designed RCT, large prospective cohort, consistent preclinical+human evidence | `"indicates"`, `"is associated with"`, `"moderate evidence suggests"` | `"universally proven"`, `"consensus across all settings"` |
| **Low** | Observational/retrospective/cross-sectional study, small cohort (`n < 50`), preprint, or single-site study | `"preliminary observational data suggest"`, `"correlated with"`, `"may be linked to"` | `"proves causation"`, `"已被证实"`, `"必然导致"`, `"公认"` |
| **Very Low** | In-vitro/animal-only without human validation, case report, `abstract_only` source, or conflicting weak studies | `"exploratory/in-vitro findings hint"`, `"evidence remains inconclusive"`, explicit caveat | Any clinical/causal certainty or consensus language |

---

## 2. Handling Tricky Literature Failure Modes

1. **Secondary Citations (`二手转引`)**: If Source A cites Source B for a number/claim and Source B is not in `/input`, mark `secondary_citation: true` in `evidence_table` and cite as `"as cited by A"` + record in `uncertainties` that primary source B was not directly inspected.
2. **Abstract-Only Sources**: Mark `abstract_only` in `uncertainties` and do NOT infer methodological details (blinding, dropouts, full covariates) absent from the abstract.
3. **Conflicting Literature**: Include `support_relation: "contradicts"` rows in `evidence_table` and explicitly contrast both findings in prose (`"While Study A (n=120) reported..., Study B (n=95) observed no significant effect..."`).
4. **Retracted / Erratum Cues**: Flag immediately in `uncertainties` and exclude from positive claim support.
