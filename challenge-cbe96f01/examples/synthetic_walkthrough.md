# Synthetic Non-Spoiler Walkthrough (`challenge-cbe96f01`)

> Note: All texts, citations, and identifiers below are 100% synthetic non-spoiler examples demonstrating the CLI workflow and output structure.

## 1. Synthetic Input Layout

```text
/input/
  case.json          # {"case_id": "SYN-CIT-01", "output_contract": {"result": "result.json"}}
  task.md            # Review instructions
  manuscript.txt     # Synthetic manuscript with an over-claimed citation, a numeric mismatch, and an external unprovided ref
  sources.txt        # Provided excerpt of Ref [1]
```

## 2. Step-by-Step Execution

```bash
# Step 1: Extract source text & build locator index
python3 -B scripts/inspect_citation_case.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json

# Step 2: Inspect /app/work/inspection.json and /app/work/source_index.json,
# evaluate all 6 required facets, and write /app/output/result.json.

# Step 3: Verify output integrity deterministically
python3 -B scripts/audit_citation_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```

Expected exit code on a valid grounded review: `0` with `"passed": true`.
