# Synthetic Walkthrough (`challenge-041f89c5` — Topic Novelty & Feasibility Evaluation)

> **Illustrative Only**: All proposals, prior works, and feasibility checks below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-TOPIC-01"`, proposing graph-based impedance forecasting on polymer membranes, alongside 2 local prior works (`PW-01`, `PW-02`) and explicit GPU compute assumption.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/audit_topic_proposal.py \
  --input-dir /input \
  --out /app/work/topic_audit.json \
  --md-out /app/work/topic_report.md

python3 -B /skills/weekly-skill/scripts/validate_topic_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/topic_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
