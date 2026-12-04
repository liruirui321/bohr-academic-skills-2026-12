# Synthetic Walkthrough (Non-Official Example) — `product-arena-03-429cc14d`

> **Notice**: All manuscript text, BibTeX/RIS records, and outputs below are 100% synthetic.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id = "SYN-CITE-001"`, requests GB/T 7714-2015 numeric output.
- `/input/refs.bib`: 2 entries — `zhang2023preprint` (arXiv preprint, DOI `10.9999/syn.10`) and `zhang2023distinct` (same author, distinct title & DOI `10.9999/syn.20`).
- `/input/refs.ris`: 1 entry — published journal version of `10.9999/syn.10` (`Journal of Synthetic Catalysts`, 2024).
- `/input/manuscript.md`: Cites `\cite{zhang2023distinct}` first, then `\cite{zhang2023preprint}` (out of order relative to raw library).

## 2. Commands Executed
```bash
python3 -B /skills/weekly-skill/scripts/manage_citations.py \
  --input-dir /input --style gbt7714_2015_numeric --out /app/work/citation_audit.json

python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --case-json /input/case.json --audit-json /app/work/citation_audit.json \
  --out-dir /app/output --out /app/work/validation_report.json
```

## 3. Expected Behavior
- `manage_citations.py` merges the BibTeX preprint and RIS journal record via `exact_doi` (`10.9999/syn.10`), upgrading venue metadata while refusing to false-merge `zhang2023distinct` (`10.9999/syn.20`).
- Renumbers citations in appearance order: `zhang2023distinct` -> `[1]`, merged `zhang2023preprint` -> `[2]`.
- `validate_citation_output.py` exits `0`. See [synthetic_result_sample.json](synthetic_result_sample.json).
