# Literature Research Quality Appraisal Playbook

## 1. Core Principle: Dimension -> Judgment -> Evidence -> Grade

Never emit generic summary praise ("well-designed, adequate sample, reliable conclusions"). Every appraisal record MUST decompose into:
1. **Four Mandatory Dimension Groups**:
   - `study_design`: Research question alignment, appropriate comparator/control, temporal/causal validity.
   - `evidence_sufficiency`: Sample size justification, sampling/selection frame, measurement/endpoint validity, statistical appropriateness.
   - `risk_of_bias`: Selection bias, confounding/performance bias, attrition/missing-data bias, selective reporting bias.
   - `reporting_completeness`: Protocol/methods reproducibility, conflicts of interest & funding, data/code availability, explicit limitations.
2. **Evidence Anchoring**: Every non-insufficient rating MUST cite `source_document_id`, `locator` (`page`, `section`, `table`, or `paragraph_id`), and an exact `verbatim_excerpt`.
3. **Strict Abstention**: When a paper is `abstract_only`, `metadata_only`, or missing its Methods/Results sections, checkpoints requiring full text MUST be marked `judgment: "cannot_evaluate"` and `rob_status: "insufficient_evidence"`.

## 2. Risk-of-Bias State Definitions

| State (`rob_status`) | Criterion |
| --- | --- |
| `definitely_present` | Direct source evidence demonstrates a methodological flaw or bias source (e.g., high unaddressed attrition, post-hoc endpoint switching, mismatched control). |
| `probably_present` | Reported methods indicate elevated vulnerability or incomplete safeguards without decisive confirmation. |
| `no_indication` | Source explicitly documents adequate safeguards (e.g., pre-registered primary outcome, blinded assessment, complete flow diagram) in full text. |
| `insufficient_evidence` | Required methodological details are unreported in available material (e.g., abstract-only record, missing supplement, unreadable table). |

## 3. Grade Aggregation Rules

- `high`: Full text available; `0` `definitely_present` bias domains; `<= 1` minor `insufficient_evidence` reporting item; core design/stats checks adequate.
- `moderate`: Full text available; `0` critical `definitely_present` flaws, or `1–2` `probably_present` / `insufficient_evidence` items that limit certainty without invalidating primary findings.
- `low`: `>= 1` `definitely_present` critical bias or `>= 2` major methodological/statistical deficiencies.
- `critical_flaw`: Retracted status, severe internal contradiction, or design incapable of supporting stated causal/comparative claim.
- `cannot_determine`: `abstract_only` / `metadata_only` / `unreadable` full text, or `>= 50%` of core checkpoints are `insufficient_evidence`.

## 4. Source-Bound Search & Incremental Import Boundary

- Only report documents, reference-graph edges, and Crossref/EuropePMC/publisher payloads actually present under `/input`.
- Explicitly separate `incremental_import_states` (local organizer corpus additions) from `query_rounds`.
- Never claim live remote completeness, global novelty ("no prior paper exists"), or latest-publication currency unless live verified sources are provided.
