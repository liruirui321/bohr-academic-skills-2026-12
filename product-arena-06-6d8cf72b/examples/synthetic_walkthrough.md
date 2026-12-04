# Synthetic End-to-End Walkthrough (Non-Spoiler Example)

> Note: 100% synthetic example for schema/interface demonstration only.

## Execution Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_paper_structure.py \
  --input-dir /input \
  --out /app/work/parsed_paper.json \
  --md-out /app/work/parsed_paper.md

python3 -B /skills/weekly-skill/scripts/build_structured_notes.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output

python3 -B /skills/weekly-skill/scripts/validate_notes_output.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

See `examples/synthetic_result_sample.json` for a sample `result.json`.
