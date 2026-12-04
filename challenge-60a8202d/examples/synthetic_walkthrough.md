# Synthetic Walkthrough (`challenge-60a8202d` — Citation Tracing & Network Discovery)

> **Illustrative Only**: All identifiers, DOIs, and citation edges below are 100% synthetic.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-CIT-01"`, with seed `S1` (`10.9999/syn.seed`), a preprint version `S1-PRE` merged into `S1`, a foundational origin `F1` cited by `S1` (`cites_backward`), and a follow-up `C1` citing `S1` (`cited_by_forward`), plus a retracted node `R1`.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/trace_citations.py \
  --input-dir /input \
  --out /app/work/citation_trace.json \
  --md-out /app/work/citation_report.md

python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --case-json /input/case.json \
  --trace-json /app/work/citation_trace.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
