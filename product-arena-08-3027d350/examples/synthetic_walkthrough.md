# Synthetic Walkthrough (V2 — Illustrative Only)

> **Note:** Synthetic demonstration only; not a real benchmark case or formal test output.

## 1. Run Multi-Backend Parser (Auto-Discovery)

```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_parse_pdf.py \
  --input-dir examples/demo_in \
  --out work/parsed_document.json \
  --md-out work/parsed_document.md
```

The parser automatically selects `pymupdf` (or falls back cleanly through `pdfplumber`, `pdftotext -bbox-layout`, `pypdf`, and pure-stdlib PDF stream decoding), isolates running headers/footers, orders two-column blocks left-column-first, reconstructs `Table 1`, preserves `45°C ± 0.5°C` and `80 μm`, and flags page 3 as `ocr_required`.

## 2. Deliver `result.json` & Validate

Write `output/result.json` matching `examples/synthetic_result_sample.json`, then run:

```bash
python3 -B /skills/weekly-skill/scripts/validate_parse_output.py \
  --out-dir output \
  --out work/validation_report.json
```

Expected exit code: `0`, `"valid": true`.
