# Synthetic Non-Spoiler Walkthrough (`challenge-9e7302fd`)

> Note: All statistical figures, cohorts, and file names below are 100% synthetic non-spoiler examples.

## 1. Synthetic Input Layout
```text
/input/
  case.json          # {"case_id": "SYN-METH-01", "output_contract": {"result": "result.json"}}
  task.md            # Methodology and statistics review task
  manuscript.txt     # Synthetic clinical trial text with paired-test error, CI/p mismatch, and omitted power calculation
```

## 2. Step-by-Step Execution
```bash
# Step 1: Extract text and run deterministic math consistency checks
python3 -B scripts/inspect_methodology_stats.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json

# Step 2: Review all 5 methodological dimensions + 6 general facets,
# clearly separating not_reported from methodological_error, and write /app/output/result.json.

# Step 3: Run deterministic auditor until exit 0
python3 -B scripts/audit_methodology_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
