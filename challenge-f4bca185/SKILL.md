---
name: literature-data-standardizer
version: 2.1.0
description: >-
  Provenance-preserving literature & bibliographic data cleaning skill
  (challenge-f4bca185). Auto-discovers input directories, ingests BibTeX/RIS/CSV/TSV/JSON,
  repairs BOM/HTML/LaTeX/mojibake, normalizes locale numbers, DOI/PMID/arXiv/authors/year,
  and units with rule_id logs, enforces context-safe dedup and scientific conflict
  detection, and emits cleaned_data.csv plus symmetric result.json.
---

# Literature & Bibliographic Data Cleaning (`challenge-f4bca185`)

Auto-discovers input across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only implicit directories. Work under `/app/work`, deliver `/app/output/cleaned_data.csv` and symmetric `/app/output/result.json` (zero unrequested sidecars), and never impute missing values, guess unknown units, fabricate invalid years/DOIs, or merge differing experimental contexts.

---

## Step 1 — Ingest Inputs, Normalize Formats & Assemble Result

```bash
python3 -B /skills/weekly-skill/scripts/clean_literature_data.py \
  --out-json /app/work/cleaned_bundle.json \
  --out-csv /app/output/cleaned_data.csv \
  --out-result /app/output/result.json \
  --md-out /app/work/cleaning_report.md
```

Verify in `/app/work/cleaned_bundle.json` and `/app/output/result.json` using [cleaning-rules.json](references/cleaning-rules.json) and [output-schema.json](references/output-schema.json):
- **Row Identity & Encoding (`R001`, `R030–R032`)**: Preserve `source_row_id`, `source_doc`, `raw_value`, and `raw_unit` verbatim; strip UTF-8 BOM, repair reversible mojibake, decode HTML entities (`&amp;`) and LaTeX diacritics (`\"u`, `\'e`), and flag unrecoverable `\ufffd` in `uncertainties[]`.
- **Locale Numbers & Units (`R006–R019`)**: Keep missing tokens (`NA`, `NR`, `—`) strictly `null` (`is_missing: true`); parse locale decimals/thousands (`0,25`, `1,234.5`), `±` values, `[low, high]` intervals, and inequalities (`<`, `>`, `≤`, `≥`).
- **Formula-Logged Conversion**: Convert temperature, pressure, time, uptake, flux, concentration, and `%` with explicit `conversion_formula` and `rule_id` in `change_log[]`; quarantine unknown units (`normalized_value: null`, `conversion_status: "unknown_unit"`).
- **Bibliographic Fields (`R040–R044`)**: Normalize DOIs (`10.xxxx/...` lowercase), PMIDs (digits), arXiv IDs, authors (`"Last, First"`), journals, and integer years (`1400–2100`); leave malformed years/DOIs/PMIDs `null` in `pending_review[]`.

---

## Step 2 — Context-Safe Dedup, Conflict Distinction & Reconciliation

1. **Bibliographic Dedup (`R050–R051`)**: Merge via `exact_doi`, `exact_pmid`, `exact_arxiv`, `exact_bib`, then `normalized_title + first_author_surname + year` using field completeness merge; block merges when non-empty DOIs/PMIDs conflict (`identifier_conflict`).
2. **Measurement Dedup & Conflict Distinction (`R020–R021`)**: Merge measurement rows only when `(source_doc, entity, metric, condition_signature, value)` match identically—never across differing temperatures, pressures, pH, solvents, `sample_id`, or `source_doc`. Distinguish deterministic unit conversion from genuine `scientific_conflict` across records/sources and preserve conflicting rows separately.
3. **Count Reconciliation**: Guarantee `raw_records - exact_duplicates_removed - normalized_duplicates_removed == unique_records`.

---

## Step 3 — Validate `/app/output/result.json` & `cleaned_data.csv`

```bash
python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --cleaned-bundle /app/work/cleaned_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

Keep `status="success"` when core cleaning succeeds cleanly (even with routine missing cells kept `null`); reserve `status="partial"` for corrupt/unreadable files, `\ufffd` artifacts, unknown units, scientific conflicts, or invalid/conflicting DOIs, PMIDs, or years (`"cannot_determine"` if zero valid records). Keep top-level keys of `result.json` 100% symmetric (never copy `output_contract` path specs as keys) and resolve any validation error until exit code `0`.

---

## Failure & Edge-Case Handling

- **Missingness & Unknown Units**: Never impute `NA`/`NR`/`—` or guess unknown conversion factors; keep `normalized_value: null`.
- **Invalid Identifiers or Years**: Never fabricate DOIs, PMIDs, or years; keep `null` and log to `pending_review[]`.
- **Distinct Contexts**: Never merge rows with differing temperatures, pressures, pH, solvents, `sample_id`, or `source_doc`.
- **Scientific Conflicts**: Preserve conflicting rows under matched conditions; literal unit conversion never silences a genuine conflict.
- **Zero Unrequested Sidecars**: Deliver only `result.json`, `cleaned_data.csv`, and contract-requested files in `/app/output/`.

For rule priority and conflict resolution details, read [data-cleaning-playbook.md](references/data-cleaning-playbook.md).
