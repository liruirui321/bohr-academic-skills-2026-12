---
name: literature-data-standardizer
version: 2.0.0
description: >-
  Provenance-preserving literature & bibliographic data cleaning skill
  (challenge-f4bca185). Ingests BibTeX (.bib), RIS (.ris), CSV/TSV, and JSON,
  repairs UTF-8 BOM, HTML entities, LaTeX diacritics, and mojibake, normalizes
  DOI/PMID/arXiv/authors/journal/year and measurement units with rule_id logs,
  resolves duplicates with field completeness merge and count reconciliation,
  and never fabricates missing years/values or merges distinct experimental contexts.
---

# Literature & Bibliographic Data Cleaning (`challenge-f4bca185`)

Follow this protocol for `/input/case.json`, `/input/task.md`, and all supplied bibliographic/tabular files (`.bib`, `.ris`, `.csv`, `.tsv`, `.json`, `.jsonl`). Work under `/app/work`, deliver `/app/output/cleaned_data.csv` and `/app/output/result.json` (zero unrequested sidecars), and never impute missing values, guess unknown units, fabricate invalid years/DOIs, or merge differing experimental contexts.

## Step 1 — Ingest Multi-Format Inputs, Clean & Assemble Result

```bash
python3 -B /skills/weekly-skill/scripts/clean_literature_data.py \
  --input-dir /input \
  --out-json /app/work/cleaned_bundle.json \
  --out-csv /app/output/cleaned_data.csv \
  --out-result /app/output/result.json \
  --md-out /app/work/cleaning_report.md
```

Verify in `/app/work/cleaned_bundle.json` and `/app/output/result.json` using [cleaning-rules.json](references/cleaning-rules.json) and [output-schema.json](references/output-schema.json):
- **Encoding & Text Repair (`R030–R032`)**: Strip UTF-8 BOM, repair reversible mojibake, decode HTML entities (`&amp;`) and LaTeX diacritics (`\"u`, `\'e`), and normalize whitespace/punctuation while preserving `raw_value`/raw fields verbatim.
- **Bibliographic Canonicalization (`R040–R044`)**: Normalize DOIs (`10.xxxx/...` lowercase), PMIDs (digits), arXiv IDs, authors (`"Last, First"`), journals, and integer years (`1400–2100`); leave malformed years/DOIs/PMIDs `null` and log in `pending_review[]`.
- **Unit & Interval Conversion (`R006–R019`)**: Keep missing tokens (`NA`, `NR`, `—`) strictly `null`; convert known units with explicit formulas; quarantine unknown units as `normalized_value: null`.

---

## Step 2 — Context-Safe Deduplication & Count Reconciliation

1. **Bibliographic Dedup (`R050–R051`)**: Resolve duplicates by `exact_doi`, `exact_pmid`, `exact_arxiv`, `exact_bib`, then `normalized_title + first_author_surname + year`, applying **field completeness merge** (never silently dropping metadata) while blocking merges when non-empty DOIs/PMIDs conflict.
2. **Measurement Dedup & Conflicts (`R020–R021`)**: Merge measurement rows only when `(source_doc, entity, metric, condition_signature, value)` match; preserve differing values under matched conditions as `scientific_conflict`.
3. **Exact Reconciliation**: Verify `raw_records - exact_duplicates_removed - normalized_duplicates_removed == unique_records`.

---

## Step 3 — Validate `/app/output/result.json` & `cleaned_data.csv`

```bash
python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json \
  --cleaned-bundle /app/work/cleaned_bundle.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```

Keep `status="success"` whenever core cleaning/deduplication succeeds cleanly (even with routine `missing_value_count > 0` cleanly kept `null`); reserve `status="partial"` for unrecoverable file corruption, `\ufffd` artifacts, unknown units, scientific conflicts, or conflicting/invalid DOIs, PMIDs, or years. Resolve any validation error until exit code `0`.

## Failure & Edge-Case Handling
- **Missingness**: Preserve `NA`, `NR`, `—`, and empty cells strictly as `null` (`is_missing: true`) without forcing `status="partial"`; never impute.
- **Unknown units**: Leave `normalized_value: null`, set `conversion_status: "unknown_unit"`, and quarantine to `pending_review[]`.
- **Invalid identifiers or years**: Leave `doi_canonical`/`pmid_canonical`/`year_clean` as `null` and log to `pending_review[]`; never fabricate values.
- **Conflicting identifiers**: Never merge records sharing title/author/year if their non-empty DOIs or PMIDs conflict; emit `identifier_conflict`.
- **Distinct experimental contexts**: Never merge measurement rows across differing temperatures, pressures, pH, or `source_doc`.
- **Corrupt or missing inputs**: Flag unreadable files or `\ufffd` encoding errors in `uncertainties[]` and mark `status="partial"` (or `"cannot_determine"` if zero valid records).
- **Zero unrequested sidecars**: Deliver only `result.json`, `cleaned_data.csv`, and contract-requested files in `/app/output/`.

For rule priority and conflict resolution details, read [data-cleaning-playbook.md](references/data-cleaning-playbook.md).
