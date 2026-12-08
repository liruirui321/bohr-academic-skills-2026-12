---
name: scientific-data-cleaning-auditor
version: 3.0.0
description: >-
  Workorder-driven scientific data cleaning and reconciled quality-audit skill (challenge-a0e888fa).
  Reads data dictionaries, per-field sentinel-and-unit-rules, and cleaning workorders before altering
  data; detects storage/encoding faults; distinguishes unreported missingness, below-LOD, invalid
  faults, and true zero without unauthorized imputation; deduplicates by normalized primary keys;
  logs reversible conversion factors in applied_rules.json; and reconciles every output CSV 100%.
---

# Scientific Data Cleaning & Quality Audit (`challenge-a0e888fa`)

Follow this 5-step protocol for `/input/case.json`, `/input/task.md`, data dictionaries, `sentinel-and-unit-rules.json`, cleaning workorders, and raw CSV/TSV/SQLite tables. Work under `/app/work`, write deliverables to `/app/output`, never overwrite `/input`, and never impute missing/invalid cells.

---

## Step 1 — Inspect Workorder, Field Rules & Storage/Encoding Faults

Run the zero-dependency cleaner & fault profiler first:
```bash
python3 -B /skills/weekly-skill/scripts/profile_and_clean.py \
  --input-dir /input \
  --work-dir /app/work \
  --out-dir /app/output \
  --rules-out /app/output/applied_rules.json \
  --out /app/work/cleaning_audit.json \
  --md-out /app/work/cleaning_report.md
```
Confirm from `/app/work/cleaning_audit.json`:
- `case_id`, `output_contract`, data dictionary bounds, `sentinel-and-unit-rules.json`, and cleaning workorder steps.
- Only cite files actually present under `/input` (never assume `quality-gold.md`).
- Detected encoding/storage faults: BOM (`utf-8-sig`), `gb18030`/`latin-1`, unicode minus (`−`), comma separators, and delimiter shifts.

---

## Step 2 — Classify Per-Field Missingness Without Imputation

Follow [cleaning-workorder-playbook.md](references/cleaning-workorder-playbook.md) and [sentinel-and-unit-rules.json](references/sentinel-and-unit-rules.json):
- Apply **per-field sentinel & unit rules** first (respecting `preserve_negative_sentinels` / column `missing_tokens` instead of blind global overrides). Separate 4 states strictly (never collapse into `0` or column mean):
  1. `true_zero`: Literal measured `0` / `0.0`.
  2. `below_lod`: `<LOD`, `<0.01`, `BDL`, `ND` (flagged, raw value preserved).
  3. `missing_unreported`: Blank, `NA`, `null`, or permitted field sentinel -> `""` (empty CSV cell).
  4. `invalid_or_corrupt`: Unparseable/corrupt strings cleared to `""` and logged.
- Check QC bounds (`min`/`max`) and log `change_log` without silent outlier deletion.

---

## Step 3 — Deduplicate Primary Keys & Log Reversible Unit Conversions

1. **Normalized PK Deduplication**: Remove byte-exact duplicates first, then deduplicate on canonical key (`lower().strip().replace(/[\s_\-]+/, '')`), logging `kept_row_index`, `dropped_row_index`, and flagging conflicting non-PK values in `uncertainties`.
2. **Reversible Conversion Rules**: Standardize unambiguous dates (`YYYY-MM-DD`) and convert units strictly via explicit factors/offsets (`factor`, `inverse_factor`) in `/app/output/applied_rules.json`; preserve ambiguous slash dates/unconvertible units in `uncertainties`.

---

## Step 4 — Assemble `/app/output/result.json` & Reconcile Counts

Verify `raw_rows - duplicates_removed - excluded_invalid_rows == cleaned_rows` and exact per-column count parity (using `per_table_reports` for multi-table cases) across every exported CSV. Write `/app/output/result.json` (`case_id`, `status`, `status_reason`, `result`, grounded verbatim `evidence[]`, `uncertainties[]`).

---

## Step 5 — Run Full-Directory CSV Reconciliation Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/cleaning_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Validates `applied_rules.json` reversibility (`factor * inverse_factor ≈ 1`) and re-reads **every** `.csv` in `/app/output/` and `/app/output/cleaned/` row-by-row against `data_quality_report` until exit `0`.
