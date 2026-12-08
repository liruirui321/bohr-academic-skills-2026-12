# Evidence Grading & Epistemic Calibration Playbook (`challenge-b810ef56`)

## 1. Epistemic Modality & Strength Grading Rubric

| Grade | Epistemic Modality | Typical Study Basis | Allowed Prose Register | Forbidden Escalation |
| --- | --- | --- | --- | --- |
| **High** | `strong_causal_consensus` | Systematic reviews, meta-analyses, multi-RCT consensus, clinical guidelines | `"meta-analytic consensus indicates"`, `"consistently reduces"` | Extrapolating beyond tested population/dose |
| **Moderate** | `moderate_trial` | Single well-designed primary RCT (`preprint` excluded) | `"trial evidence indicates (n=...)"`, `"moderately supports"` | `"universally established"`, `"domain consensus"` |
| **Low** | `correlational_tentative` | Observational/retrospective/cross-sectional cohort, `preprint`, `abstract_only` | `"observational evidence suggests"`, `"is associated with"` | `"proves causation"`, `"causes"`, `"已被充分证实"`, `"必然导致"` |
| **Very Low** | `exploratory_preclinical` | In-vitro/animal-only without human validation, case report, retracted source | `"preliminary preclinical findings suggest"`, `"remains inconclusive"` | Any clinical/causal certainty or consensus language |

---

## 2. Claim-to-Evidence Binding & Conflict Disclosure

1. **Strict Binding Matrix**: Every claim in `claim_evidence_matrix[]` binds `claim_id -> supporting_record_ids[] + verbatim_excerpt + locator + study_design + epistemic_modality`.
2. **Anti-Cherry-Picking**: Never omit negative or null studies (`support_relation: "contradicts"`). Present both positive and dissenting findings with sample sizes and experimental conditions.
3. **Secondary Citations & Abstract-Only**: Mark `secondary_citation: true` or `abstract_only` in `uncertainties[]`; never invent unprinted methodological details.
4. **Submission-Ready Prose**: Deliver clean academic prose free of placeholder tags (`TODO`/`TBD`) and meta-prefixes (`"Here is the draft:"`, `"Abstract-only report... indicates:"`).
