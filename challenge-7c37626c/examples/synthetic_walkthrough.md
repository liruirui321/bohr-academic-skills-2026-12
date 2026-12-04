# Synthetic End-to-End Walkthrough (Non-Spoiler Example)

> Note: 100% synthetic example for MathML parsing and AST verification demonstration only.

## Execution Commands
```bash
python3 -B /skills/weekly-skill/scripts/parse_mathml_and_tex.py \
  --input-dir /input \
  --out /app/work/formulas_extracted.json \
  --md-out /app/work/formulas_extracted.md

python3 -B /skills/weekly-skill/scripts/verify_formula_math.py \
  --case-json /input/case.json \
  --extracted-json /app/work/formulas_extracted.json \
  --out-dir /app/output

python3 -B /skills/weekly-skill/scripts/validate_math_output.py \
  --case-json /input/case.json \
  --extracted-json /app/work/formulas_extracted.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

See `examples/synthetic_result_sample.json` for a sample `result.json` with MathML conversion, variable provenance, and AST verification.
