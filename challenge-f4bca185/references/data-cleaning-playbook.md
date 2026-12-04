# Literature Data Cleaning & Standardization Playbook (`challenge-f4bca185`)

## 1. Rule Priority Order

1. **Row Identity & Raw Value Lock (`R001`)**: Assign/preserve `source_row_id`, `source_doc`, `page`, `table_id`, `raw_value`, and `raw_unit`. Never overwrite raw columns.
2. **Schema & Column Alignment (`R002–R005`)**: Map known column aliases (`sample`/`material` -> `entity`; `val`/`measurement` -> `value`; `T`/`temp` -> `temperature`, etc.). Preserve unmapped columns in `extra_fields` and list them in `unmapped_columns[]`.
3. **Missingness Preservation (`R006`)**: Values matching `""`, `"na"`, `"n/a"`, `"nr"`, `"not reported"`, `"-"`, `"—"`, `"null"`, `"none"` are marked `is_missing: true` with `normalized_value: null`. Never impute.
4. **Numeric, Uncertainty & Interval Parsing (`R007–R009`)**:
   - Scalar: `142.5`
   - Plus-minus: `45 ± 0.5` or `45 +/- 0.5` -> `value=45.0, uncertainty=0.5`
   - Range: `10-20` or `[10, 20]` -> `range_low=10.0, range_high=20.0, midpoint=15.0`
   - Inequality: `< 0.05` -> `comparator="<", value=0.05`
5. **Unit Conversion (`R010–R019`)**: Convert recognized units using explicit formulas (`K = °C + 273.15`, `MPa = bar * 0.1`, `mg/g = mmol/g * molar_mass` only if molar mass is known — otherwise flag `requires_molar_mass`). Unknown units stay `normalized_value: null` and enter `pending_review[]`.
6. **Context-Safe Deduplication (`R020`)**: Merge ONLY when `(source_doc, entity_canonical, metric_canonical, condition_signature, context_hash)` are identical. Different experimental conditions (e.g., `298 K` vs `323 K`, or `pH 4` vs `pH 7`, or different `source_doc`) MUST NEVER be merged.
7. **Scientific Conflict Detection (`R021`)**: When two records share `(entity_canonical, metric_canonical, condition_signature)` with normalized values differing by `> conflict_rel_tol` (default 5%), flag `scientific_conflict` in `pending_review[]` and `uncertainties[]`. Literal unit conversion never settles a scientific conflict.
