# Paper Reproduction & Verification Playbook (`challenge-da62e8d4`)

## 1. Core Invariants

1. **Missing Artifact Transparency**: Never silently omit missing author repositories, raw datasets, or proprietary dependencies. Record every missing item in `missing_artifacts[]` and propagate to `uncertainties[]`.
2. **Parameter Provenance Tagging**: Every hyperparameter in `parameter_table[]` must carry one of four tags:
   - `explicit_in_paper`: Directly stated in paper text, table, or appendix.
   - `inferred_from_code`: Not stated in paper text, deduced from provided implementation.
   - `default_fallback`: Library/framework default used when neither paper nor snippet fixes a value.
   - `conflict_unresolved`: Paper text/appendix and code specify conflicting values.
3. **Pre-Registered Tolerance Arithmetic**:
   - `abs_diff = abs(observed_value - target_value)`
   - `rel_diff = abs_diff / abs(target_value)` when `target_value != 0`
   - `within_tolerance` must be `true` iff `abs_diff <= abs_tol` (or `rel_diff <= rel_tol` when relative tolerance governs). Never mark `within_tolerance: true` if tolerances are exceeded.
4. **Mandatory Discrepancy Attribution**:
   - Every failed metric (`within_tolerance == false`) or divergent candidate method requires a concrete entry in `discrepancy_attributions[]` referencing a valid code from [discrepancy-taxonomy.json](discrepancy-taxonomy.json) and verifiable evidence from logs or source lines.
5. **Scope Honesty**:
   - Explicitly separate local/synthetic candidate method verification from full original author repositories, physical wet-lab experiments, or exhaustive external benchmarks (e.g., full PMLB).
