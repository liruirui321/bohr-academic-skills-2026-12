# Synthetic Walkthrough (`challenge-da62e8d4` — Paper Reproduction & Method Verification)

> **Illustrative Only**: All scripts, hyperparameters, and tolerance figures below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-REPRO-01"`, target metric `rmse = 0.0500` (`abs_tol = 0.005`), plus `missing_artifacts=["original_author_repo_v1"]`.
- `/input/candidate_a.py` & `/input/candidate_b.py`: Two synthetic numerical solvers; Candidate A matches within tolerance (`rmse = 0.0512`, `abs_diff = 0.0012`), while Candidate B diverges (`rmse = 0.0890`, `abs_diff = 0.0390`) due to `default_fallback` regularization parameter (`lambda = 0.1` instead of `0.01`).

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_repro_workspace.py \
  --input-dir /input \
  --exec-candidates \
  --out /app/work/repro_audit.json \
  --md-out /app/work/repro_report.md

python3 -B /skills/weekly-skill/scripts/validate_repro_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/repro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
