# Synthetic Walkthrough (`challenge-80dd5ddc` — Research Knowledge-Base QA)

> **Illustrative Only**: All documents, hashes, and questions below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/notes/protocol_v1.md` (`v1`) and `/input/notes/protocol_v2.md` (`v2`, updated annealing temperature).
- `/input/notes/protocol_v2_copy.md` (exact SHA-256 duplicate of `v2`).
- `/input/case.json`: `case_id="SYN-KB-01"`, asking:
  - `Q-001`: What annealing temperature is specified across versions? (`conflicting_sources`, citing both `v1` and `v2`).
  - `Q-002`: What XRD instrument serial number was used? (`insufficient_evidence_in_kb`, specifying missing lab instrument log).

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/index_and_query_kb.py \
  --input-dir /input \
  --out /app/work/kb_index.json \
  --md-out /app/work/kb_report.md

python3 -B /skills/weekly-skill/scripts/validate_kb_qa_output.py \
  --case-json /input/case.json \
  --index-json /app/work/kb_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
