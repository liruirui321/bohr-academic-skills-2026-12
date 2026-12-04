# Topic Formulation, Novelty & Feasibility Playbook (`challenge-041f89c5`)

## 1. Falsifiable Research Question Five-Part Contract
Every `question_formulation` object must include:
1. `target_subject`: specific system, cohort, material, or benchmark
2. `key_variables`: measurable independent/dependent/confounding variables
3. `comparison_baseline`: named baseline method or control condition
4. `expected_claim`: directional or quantitative hypothesis
5. `falsification_condition`: concrete outcome that refutes the hypothesis

## 2. Anti-Overclaim Novelty Rules
- Never extrapolate from a bounded local corpus (`9`–`10` sources or finite candidate set) to `"nobody has ever studied this"` or `"globally unprecedented"`.
- Separate `method_innovation` (new algorithmic/experimental mechanism) from `scenario_transfer` (applying an existing mechanism to a new domain), `data_innovation`, and `conclusion_revision`.
- Every novelty claim must cite `closest_prior_work_ids[]` and state explicitly what is already covered vs. incremental.

## 3. Conditional Feasibility Prerequisites
Audit all five dimensions (`data`, `compute`, `experimental_setup`, `time_window`, `team_capability`), tagging each as:
- `verified_in_input`: explicitly confirmed by supplied case artifacts
- `explicit_assumption`: not confirmed in input; stated explicitly as a required assumption
- `missing_or_blocked`: explicitly absent, restricted, or infeasible in input
