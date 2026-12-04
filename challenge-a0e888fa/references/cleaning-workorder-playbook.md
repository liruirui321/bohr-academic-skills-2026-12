# Workorder-Driven Scientific Data Cleaning Playbook (`challenge-a0e888fa`)

## 1. Non-Negotiable Cleaning Guardrails
1. **Immutable Input Snapshot**: Compute SHA-256 and raw row/column counts on `/input` before any transformation. Never overwrite files in `/input`.
2. **No Unauthorized Imputation or Population Inference**: Especially on published aggregate table transcriptions, NEVER impute missing or invalid cells using column means, medians, or `0`, and NEVER infer population statistics beyond reported cells.
3. **No Fabricated Auxiliary Files**: Do not assume or reference an unprovided `quality-gold.md` file; ground every rule in `/input/case.json`, `task.md`, data dictionaries, and cleaning workorders actually present.

## 2. Five Core Operations
1. **Storage & Encoding Repair**: Detect UTF-8 BOM, `gb18030`/`latin-1` fallbacks, replacement chars (`\ufffd`), unicode minus (`\u2212`), stray whitespace, and comma thousand separators (`1,250.5` -> `1250.5`).
2. **4-Way Missingness & Sentinel Classification**:
   - `true_zero`: `0`, `0.0` (kept as numeric `0.0`)
   - `below_lod`: `nd`, `n.d.`, `<lod`, `bdl`, `<0.05` (preserved/flagged, never forced to `0` unless explicitly ordered)
   - `missing_unreported`: `""`, `na`, `n/a`, `null`, `none`, `-999`, `-9999`, `missing` (normalized to empty/null in cleaned CSV while preserving raw token in `change_log`)
   - `invalid_or_corrupt`: unparseable non-numeric tokens in numeric fields (flagged in `invalid_fault_count` & `uncertainties`)
3. **Exact & Key-Normalized Deduplication**: Normalize primary key strings (trim, collapse spaces, strip punctuation/case differences if configured) and document which duplicate was kept vs removed.
4. **Reversible Unit & Date Standardization**: Apply exact dictionary factors (`ug/mL` -> `mg/L` `* 1.0`, `ug/L` -> `mg/L` `* 0.001`, etc.) and record `from_unit`, `to_unit`, `factor` in `unit_conversion_map`.
5. **Reconciled Field-Level Quality Report**: Verify `raw_rows - duplicates_removed - excluded_rows == cleaned_rows` and exact column-by-column parity between `data_quality_report` and the emitted cleaned CSV/JSON.
