# Synthetic Walkthrough — Scientific Literature Translator (Reading 03)

> **Note**: All inputs and outputs below are **100% synthetic** for interface demonstration only.

## 1. Synthetic Input

`/input/` contains:
- `case.json` (`case_id: "SYN-READ03-DEMO"`, `direction: "en->zh"`, `output_contract`)
- `terms.json` locking `"photocatalytic degradation" -> "光催化降解"` and `"band gap" -> "带隙"`
- `paper_excerpt.txt` with 3 segments including numerical conditions (`25°C`, `91.5%`), citation `[1]`, figure reference `Fig. 1`, and negation (`did not exhibit significant leaching`).

## 2. Step-by-Step Execution

```bash
# Step 1: Prepare workorder, protected tokens, and terminology lock table
python3 -B /skills/weekly-skill/scripts/prepare_translation_workorder.py \
  --input-dir /input \
  --out /app/work/translation_workorder.json \
  --md-out /app/work/translation_workorder.md

# Step 2: Translate every segment 1-to-1 into /app/output/result.json

# Step 3: Validate terminology lock, completeness, numbers, citations & negations
python3 -B /skills/weekly-skill/scripts/validate_translation_output.py \
  --case-json /input/case.json \
  --workorder-json /app/work/translation_workorder.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

See [synthetic_result_sample.json](synthetic_result_sample.json) for the expected validated output shape.
