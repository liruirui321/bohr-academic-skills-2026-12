---
name: scientific-data-cleaning-auditor
version: 1.0.0
description: >-
  Workorder-driven scientific data cleaning and reconciled quality-audit skill (challenge-a0e888fa).
  Reads data dictionaries, per-metric unit/QC rules, and cleaning workorders before modifying
  data; detects storage and encoding faults (UTF-8 BOM, GB18030/Latin-1, mojibake, unicode minus,
  delimiter shifts); distinguishes unreported missingness, below-LOD, invalid faults, and true
  zero without unauthorized imputation; deduplicates by normalized primary keys; executes
  reversible unit conversions; preserves immutable raw snapshots; and verifies 100% numeric
  reconciliation between the data quality report and cleaned output tables.
---

# Scientific Data Cleaning & Quality Audit (`challenge-a0e888fa`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, data dictionaries, per-metric QC/unit rules, cleaning workorders, and raw/faulted CSV/TSV/JSON/SQLite tables). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json`, cleaned data tables, rule/change logs, and reconciled quality report), never overwrite `/input`, and never impute missing/invalid source values or infer population statistics on published aggregate tables.

---

## Step 1 — Inspect Workorder, Data Dictionary & Storage/Encoding Faults

Run the zero-dependency cleaner & fault profiler first:
```bash
python3 -B /skills/weekly-skill/scripts/profile_and_clean.py \
  --input-dir /input \
  --work-dir /app/work \
  --out-dir /app/output \
  --out /app/work/cleaning_audit.json \
  --md-out /app/work/cleaning_report.md
```
Confirm from `/app/work/cleaning_audit.json`:
- `case_id`, `output_contract`, data dictionary fields/units, per-metric QC min/max bounds, and explicit cleaning workorder steps.
- Never assume an undocumented `quality-gold.md` file exists—only cite files actually present under `/input`.
- Detected storage/encoding faults: BOM (`utf-8-sig`), legacy encodings (`gb18030`/`latin-1`), mojibake, unicode minus (`−`), comma thousand separators, mixed delimiters, and malformed numeric strings.

---

## Step 2 — Classify Missingness & Anomalies Without Unauthorized Imputation

Follow [cleaning-workorder-playbook.md](references/cleaning-workorder-playbook.md) and [sentinel-and-unit-rules.json](references/sentinel-and-unit-rules.json):
- **Separate 4 distinct states** (never collapse them into `0` or column mean):
  1. `true_zero`: Literal measured `0` / `0.0` (retained as numeric `0`).
  2. `below_lod`: `<LOD`, `<0.01`, `BDL`, `ND` (flagged as `below_lod` with raw string preserved in provenance; not replaced by column mean).
  3. `missing_unreported`: Blank, `NA`, `null`, `-999`, `-9999` (preserved as `null`/missing unless workorder explicitly specifies a rule).
  4. `invalid_or_corrupt`: Type mismatch or unparseable storage corruption (quarantined/flagged with original raw value logged).
- **Outliers & QC Bounds**: Check values against dictionary physical bounds (`min`/`max`) and IQR flags; log `flag_keep`, `quarantine`, or `exclude_logged` per workorder—never silently delete or cap outliers without recording `change_log`.

---

## Step 3 — Deduplicate Primary Keys & Apply Reversible Unit/Format Conversions

1. **Primary-Key Deduplication**: Identify exact row duplicates and normalized-key near-duplicates (case/whitespace/separator variations in IDs/keys). Record `kept_row_index`, `dropped_row_indices`, and `tie_break_rationale`.
2. **Reversible Format & Unit Conversion**: Normalize ISO dates (`YYYY-MM-DD`), strip whitespace/unicode minus, and convert heterogeneous units (`ug/L` -> `mg/L`, `ug/mL` -> `mg/L`, etc.) strictly via explicit conversion factors (`unit_conversion_map`). If a column's unit is missing or ambiguous, do NOT guess—record it in `uncertainties`.

---

## Step 4 — Reconcile Field-Level Quality Report & Assemble `/app/output/result.json`

Verify exact conservation across raw and cleaned tables:
- `raw_rows - duplicates_removed - excluded_invalid_rows == cleaned_rows`
- Every column's `missing_count`, `below_lod_count`, `invalid_fault_count`, `true_zero_count`, `unit_converted_count`, and `qc_out_of_bounds_count` in `data_quality_report` MUST match the actual cleaned CSV/JSON deliverable and `change_log`.
- Assemble `/app/output/result.json` with `case_id`, all `output_contract` fields, `status` (`"success" | "partial" | "cannot_determine" | "failed"`), `status_reason`, `result` (`raw_snapshot_manifest`, `cleaning_rules_applied`, `data_quality_report`, `change_log_summary`, `cleaned_artifacts`, `reproducibility`), `evidence[]`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/cleaning_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (row count conservation mismatch, quality report numbers disagreeing with cleaned CSV, unauthorized mean/zero imputation of missing cells, missing unit conversion factor, ungrounded excerpt, or placeholder text) until exit code `0`.
