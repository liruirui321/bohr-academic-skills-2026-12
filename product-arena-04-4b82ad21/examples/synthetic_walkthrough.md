# Synthetic Walkthrough (Non-Official Example) — `product-arena-04-4b82ad21`

> **Notice**: All literature records, draft sentences, and outputs below are 100% synthetic.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id = "SYN-INTRO-001"`, supplies 3 synthetic papers (`ref_a`, `ref_b`, `ref_c`) across two technical routes (rule-based vs neural) plus method notes mentioning `Section 3.1` and `Table 2`.
- `/input/draft_notes.md`: Contains an empty cliché opener (*"In recent years, graph alignment has attracted widespread attention."*) and ungrouped notes.

## 2. Commands Executed
```bash
python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --input-dir /input --out /app/work/intro_audit.json

python3 -B /skills/weekly-skill/scripts/validate_intro_output.py \
  --case-json /input/case.json --audit-json /app/work/intro_audit.json \
  --out-dir /app/output --out /app/work/validation_report.json
```

## 3. Expected Behavior
- `audit_intro_materials.py` flags the cliché opener in `draft_notes.md` and extracts anchors `Section 3.1` and `Table 2`.
- The generated `/app/output/result.json` replaces the cliché with concrete constraint-driven background, organizes `related_work_groups[]` into 2 technical routes, derives `research_gaps[]` from `ref_a`/`ref_b`/`ref_c` limitations, and binds contributions to `Section 3.1` and `Table 2`.
- `validate_intro_output.py` exits `0`. See [synthetic_result_sample.json](synthetic_result_sample.json).
