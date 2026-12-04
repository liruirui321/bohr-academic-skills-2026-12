# Synthetic Non-Spoiler Walkthrough (`challenge-16d4414d`)

> Note: All texts, claims, and identifiers below are 100% synthetic non-spoiler examples.

## 1. Synthetic Input Layout
```text
/input/
  case.json          # {"case_id": "SYN-LOGIC-01", "output_contract": {"result": "result.json"}}
  task.md            # Logic & argumentation review task
  manuscript.txt     # Synthetic cross-sectional paper making a causal claim, dropping a promised RQ, while containing an attributed reference and a control condition
```

## 2. Step-by-Step Execution
```bash
# Step 1: Build sentence-level index and attribution/causal cues
python3 -B scripts/inspect_logic_argument_case.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json

# Step 2: Audit all 5 logic dimensions + 6 general facets at sentence granularity,
# protecting attributed viewpoints/controls from false-positive flags, and write /app/output/result.json.

# Step 3: Run deterministic auditor until exit 0
python3 -B scripts/audit_logic_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
