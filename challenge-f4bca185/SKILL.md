---
name: literature-data-standardizer
version: 1.0.0
description: >-
  Provenance-preserving scientific literature data cleaning and standardization skill
  (challenge-f4bca185). Aligns heterogeneous extracted columns to a canonical schema,
  performs formula-logged unit and interval conversions while preserving raw values and
  missingness (never imputing missing cells), flags unknown units without guessing,
  deduplicates only identical source/condition extraction duplicates (never merging
  distinct experimental contexts), detects scientific conflicts instead of overriding
  them via literal unit conversion, and emits row-level rule_id change logs.
---

# Literature Data Cleaning & Standardization (`challenge-f4bca185`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, extracted tabular/JSON records, unit/domain rules, and source papers). Work under `/app/work`, write final deliverables to `/app/output` (including `cleaned_data.csv`, `result.json` with `case_id` and all `output_contract` fields), and never impute missing values, guess unknown units, merge distinct condition contexts, or silence scientific conflicts.

---

## Step 1 — Inspect Schema, Row Identities & Domain Rules

Run the zero-dependency literature data cleaner first:
```bash
python3 -B /skills/weekly-skill/scripts/clean_literature_data.py \
  --input-dir /input \
  --out-json /app/work/cleaned_bundle.json \
  --out-csv /app/output/cleaned_data.csv \
  --md-out /app/work/cleaning_report.md
```
Confirm from `/app/work/cleaned_bundle.json`:
- `case_id`, `output_contract`, input row identities (`source_row_id`), source paper locators (`source_doc`, `page`, `table_id`), and any organizer-supplied unit/numeric domain rules.
- Unmapped columns (`unmapped_columns[]`) and encoding anomalies (`\ufffd`, malformed numbers).

---

## Step 2 — Align Fields & Normalize Formats Without Dropping Raw Values

Using [cleaning-rules.json](references/cleaning-rules.json):
1. Map heterogeneous extractor column aliases to canonical names (`R001`–`R005`), logging every unmapped column rather than dropping it silently.
2. Preserve `raw_value` and `raw_unit` verbatim on every row.
3. Parse scalar values, `value ± uncertainty`, `[low, high]` / `low–high` intervals, and censored bounds (`<`, `>`, `≤`, `≥`).
4. **Missingness Rule**: Keep `NA` / `NR` / `—` / empty cells strictly as `null` (`is_missing: true`)—**never impute or fabricate missing numbers**.

---

## Step 3 — Convert Known Units with Formulas; Quarantine Unknown Units

1. Apply numbered unit conversion rules (`R010`–`R019`) covering temperature (`°C`, `K`, `°F`), pressure (`Pa`, `kPa`, `MPa`, `bar`, `atm`, `psi`), time (`s`, `min`, `h`, `d`), mass/concentration/uptake (`mg/g`, `g/g`, `mmol/g`, `wt%`), and flux (`L m-2 h-1`, `LMH`).
2. Record exact `normalized_value`, `normalized_unit`, `conversion_formula`, `precision_digits`, and `rule_id` in `change_log[]`.
3. If a unit is unknown, ambiguous, or incompatible with the metric dimension, leave `normalized_value: null`, set `conversion_status: "unknown_unit"`, and add the row to `pending_review[]` and `uncertainties[]`—**never guess conversion factors**.

---

## Step 4 — Context-Safe Deduplication & Scientific Conflict Preservation

1. **Duplicate Extractions vs. Distinct Conditions**: Merge rows **only** when `(source_doc, entity_canonical, metric_canonical, condition_signature, context_hash)` match identically (exact/format-variant duplicate extraction). **Never merge** rows with differing experimental conditions (`temperature`, `pressure`, `pH`, `solvent`, `sample_id`, or `source_doc`).
2. **Scientific Conflicts**: When two rows share `(entity_canonical, metric_canonical, condition_signature)` yet carry incompatible normalized values (e.g., conflicting experimental measurements across sources or tables), preserve **both** rows and emit a `scientific_conflict` entry in `pending_review[]` and `uncertainties[]`—**literal unit conversion never replaces scientific conflict adjudication**.
3. Assemble `/app/output/result.json` with `case_id`, `output_contract` fields, `cleaned_records`, `merged_duplicates`, `change_log`, `pending_review`, `evidence[]`, `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json \
  --cleaned-bundle /app/work/cleaned_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (lost `source_row_id`, altered raw value, imputed missing value, context-unsafe merge, missing `rule_id` in `change_log`, unflagged unknown unit or scientific conflict, ungrounded `verbatim_excerpt`, or placeholder text) until exit code `0`.

For rule priorities, conflict resolution, and entity synonym normalization, read [data-cleaning-playbook.md](references/data-cleaning-playbook.md).
