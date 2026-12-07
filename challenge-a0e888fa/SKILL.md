---
name: scientific-data-cleaning-auditor
version: 3.2.0
description: >-
  Workorder-driven scientific data cleaning and reconciled quality-audit skill (challenge-a0e888fa).
  Reads data dictionaries, per-field sentinel-and-unit-rules, and cleaning workorders before altering
  data; repairs encoding, European decimals, invisible characters, and delimiters; separates
  missingness, below-LOD, invalid faults, and true zero without unauthorized imputation;
  disambiguates dates safely; deduplicates normalized PKs; and reconciles every output CSV 100%.
---

# Scientific Data Cleaning & Quality Audit (`challenge-a0e888fa`)

Follow this 5-step protocol for `/input/case.json`, `/input/task.md`, data dictionaries, `sentinel-and-unit-rules.json`, cleaning workorders, and raw CSV/TSV/SQLite tables. Work under `/app/work`, write contract deliverables to `/app/output`, never overwrite `/input`, and never impute missing/invalid cells.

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
- `case_id`, `output_contract`, `change_log_summary`, `cross_table_consistency`, and `tables[]`.
- Only cite files actually present under `/input` (never assume `quality-gold.md`).
- Repaired storage/encoding faults: UTF-8 BOM, `gb18030`/`latin-1`, invisible/zero-width chars, unicode minus (`−`), delimiter shifts, and European decimal commas (`12,5`, `1.250,50`) vs US thousands.

---

## Step 2 — Classify Per-Field Missingness & Dates Without Guessing

Follow [cleaning-workorder-playbook.md](references/cleaning-workorder-playbook.md) and [sentinel-and-unit-rules.json](references/sentinel-and-unit-rules.json):
- Apply **per-field sentinel & unit rules** first (respecting `preserve_negative_sentinels` and column `missing_tokens`). Strictly separate 4 states without mean/zero imputation:
  1. `true_zero`: Literal measured `0` / `0.0`.
  2. `below_lod`: `<LOD`, `<0.01`, `BDL`, `ND` (flagged, raw value preserved).
  3. `missing_unreported`: Blank, `NA`, `null`, or permitted sentinel -> `""`.
  4. `invalid_or_corrupt`: Unparseable cells cleared to `""` and logged in `change_log` (resolved cleaning step; do NOT mark `status="partial"` solely for cleared cells).
- Normalize unambiguous dates (`YYYY-MM-DD`, `2026年5月15日`, column-verified `DD/MM` or `MM/DD`); preserve genuinely ambiguous `MM/DD` vs `DD/MM` dates raw and log `ambiguous_date_format` in `uncertainties`.

---

## Step 3 — Deduplicate Primary Keys & Log Reversible Unit Conversions

1. **Normalized PK Deduplication**: Remove exact duplicates first, then canonical PK duplicates (`lower().strip().replace(/[\s_\-]+/, '')` after stripping zero-width chars), logging `kept_row_index` and `dropped_row_index`.
2. **Reversible Unit Conversions**: Convert supported units (`µg/L`/`μg/L`/`mg/dL` <-> `mg/L`, `°C` <-> `K`, `%` <-> `fraction`) with `factor` and `inverse_factor` in `/app/output/applied_rules.json`; only escalate unresolvable molar-mass conversions (`mg/dL <-> mmol/L`) without `molecular_weight` to `uncertainties`.

---

## Step 4 — Assemble `/app/output/result.json` & Reconcile Counts

Verify `raw_rows - duplicates_removed - excluded_invalid_rows == cleaned_rows` and exact per-column count parity across every exported CSV. Set `status="success"` whenever all workorder steps complete cleanly; use `"partial"` only when genuinely unresolvable blockers exist (`ambiguous_date_format`, `ambiguous_unit_conversion`, or missing inputs).

---

## Step 5 — Run Full-Directory CSV Reconciliation Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/cleaning_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Validates `applied_rules.json` reversibility (`factor * inverse_factor ≈ 1`) and reconciles **every** `.csv` in `/app/output/` and `/app/output/cleaned/` against `data_quality_report` until exit `0`.
