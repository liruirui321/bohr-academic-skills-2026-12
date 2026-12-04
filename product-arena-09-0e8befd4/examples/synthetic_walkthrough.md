# Synthetic End-to-End Walkthrough (Non-Spoiler Example)

> Note: 100% synthetic example for Nanopublication schema demonstration only.

## Execution Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_nanopub_source.py \
  --input-dir /input \
  --out /app/work/source_index.json \
  --md-out /app/work/source_index.md

python3 -B /skills/weekly-skill/scripts/build_and_lint_nanopub.py \
  --case-json /input/case.json \
  --source-json /app/work/source_index.json \
  --out-dir /app/output

python3 -B /skills/weekly-skill/scripts/validate_nanopub_output.py \
  --case-json /input/case.json \
  --source-json /app/work/source_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

See `examples/synthetic_result_sample.json` for a sample `result.json` showing compound sentence splitting into atomic Nanopublications.
