# Synthetic Translation Walkthrough (V2 — Illustrative Only)

> **Note:** Synthetic demonstration only; not a real benchmark case or formal test output.

## 1. Build Workorder (Auto-Discovery)
```bash
python3 -B /skills/weekly-skill/scripts/prepare_translation_workorder.py \
  --input-dir examples/demo_in \
  --out work/translation_workorder.json
```

## 2. Translate & Audit in 1 Fast Call
Write `output/result.json` matching `examples/synthetic_result_sample.json`, then run:
```bash
python3 -B /skills/weekly-skill/scripts/audit_bilingual_draft.py \
  --result-json output/result.json \
  --workorder-json work/translation_workorder.json
```

## 3. Zero-Deadlock Validation
```bash
python3 -B /skills/weekly-skill/scripts/validate_translation_output.py \
  --out-dir output \
  --out work/validation_report.json
```
Expected exit code: `0`, `"valid": true`.
