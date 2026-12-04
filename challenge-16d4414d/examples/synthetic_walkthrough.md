# Synthetic Non-Spoiler Walkthrough (`challenge-16d4414d`, v2.0.0)

> Note: All texts, claims, and identifiers below are 100% synthetic non-spoiler examples.

## 1. Synthetic Input Layout
```text
/input/
  case.json          # {"case_id": "SYN-LOGIC-01", "output_contract": {"result": "result.json"}} (optional; auto-discovered)
  task.md            # Logic & argumentation review task
  manuscript.txt     # Synthetic cross-sectional paper making a causal claim, dropping a promised RQ, while containing an attributed reference and a control condition
```

## 2. Step-by-Step Execution
```bash
# Step 1: Build sentence-level index, cross-section diffs, and attribution/control guards
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/inspect_logic_argument_case.py \
  --input-dir /input \
  --out /app/work/inspection.json

# Step 2: Audit all 5 logic dimensions + 6 general facets at sentence granularity,
# protecting attributed viewpoints/controls/limitations from false-positive flags,
# and write /app/output/result.json (plus any output_contract files).

# Step 3: Run non-deadlocking deterministic auditor (exit 0 when critical_errors == [])
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/audit_logic_output.py \
  --input-dir /input \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
