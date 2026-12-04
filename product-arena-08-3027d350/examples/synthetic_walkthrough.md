# Synthetic Walkthrough — Scientific PDF Layout Parser (Reading 01)

> **Note**: All inputs and outputs below are **100% synthetic** for interface demonstration only.

## 1. Synthetic Input Layout

Suppose `/input/case.json` contains:
```json
{
  "case_id": "SYN-READ01-DEMO",
  "materials": ["sample_two_col.pdf"],
  "output_contract": {
    "result_json": {"type": "path", "required": true, "value": "result.json"}
  }
}
```
And `/input/sample_two_col.pdf` is a 2-page synthetic two-column paper with:
- Page 1 full-width title `"Synthetic Catalytic Membrane Study"` and 2-column body (`1. Introduction`, `2. Experimental` with `65°C ± 1°C`, `50 μm`).
- Repeated running header `"Journal of Synthetic Tests | Vol. 1"` on Pages 1–2.
- Page 2 `Table 1` comparing catalyst loading and conversion rate, plus an image-only box labeled `[Scan Placeholder]`.

## 2. Step-by-Step Execution

```bash
# Step 1: Parse layout, fix column order, strip running headers, extract tables & formulas
python3 -B /skills/weekly-skill/scripts/inspect_and_parse_pdf.py \
  --input-dir /input \
  --out /app/work/parsed_document.json \
  --md-out /app/work/parsed_document.md

# Step 2: Assemble /app/output/result.json using parsed_document.json provenance

# Step 3: Run 10-point deterministic validation
python3 -B /skills/weekly-skill/scripts/validate_parse_output.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_document.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

See [synthetic_result_sample.json](synthetic_result_sample.json) for the expected validated output shape.
