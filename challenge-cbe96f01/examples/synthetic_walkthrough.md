# Synthetic Non-Spoiler Walkthrough (`challenge-cbe96f01`, V2)

> **SYNTHETIC EXAMPLE NOTICE**: All texts, citations, authors, and identifiers below are 100% synthetic non-spoiler fixtures demonstrating the V2 CLI workflow and output structure.

## 1. Synthetic Input Layout

```text
/input/
  case.json          # Optional: {"case_id": "SYN-CIT-01", "output_contract": {"result": "result.json"}}
  task.md            # Optional: Review instructions
  manuscript.txt     # Synthetic manuscript with numbered [1] + author-year (Smith, 2021) citations & numeric mismatch
  refs.bib           # Synthetic BibTeX entries
  sources.txt        # Provided excerpt of Ref [1]
```

## 2. Step-by-Step Execution (Auto-Discovery)

```bash
# Step 1: Extract source text (pdftotext + fitz fallback), clean hyphenation,
# and generate claim_citation_cross_check + numeric_cross_check_table (< 2s)
python3 -B scripts/inspect_citation_case.py \
  --input-dir /input \
  --out /app/work/inspection.json

# Step 2: Inspect /app/work/inspection.json and /app/work/source_index.json,
# evaluate all 6 required facets, and write /app/output/result.json
# (plus any custom paths declared in case.json output_contract).

# Step 3: Run non-deadlocking validator
python3 -B scripts/audit_citation_output.py \
  --input-dir /input \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```

Expected exit code on a valid grounded review: `0` with `"passed": true`, `"critical_errors": []`, and `"warnings": []` (see [synthetic_result_sample.json](synthetic_result_sample.json) for a synthetic payload example).
