# Synthetic Walkthrough (`challenge-51977f9b` — Systematic Literature Review, V2)

> **Illustrative Only**: All identifiers, records, and screening counts below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Multi-Source Input Layout
- `/input/case.json`: `case_id="SYN-SR-01"`, containing 5 raw bibliographic records (`REC-01`..`REC-04` + 1 DOI duplicate `REC-01-DUP`):
  - `duplicates_removed = 1`, `screened_title_abstract = 4`
  - `excluded_title_abstract = 1` (`REC-03`, violated `E_OUTSIDE_TIME_WINDOW`)
  - `fulltext_assessed = 3`, `excluded_fulltext = 1` (`REC-04`, violated `E_UNAVAILABLE_FULLTEXT`)
  - `included_count = 2` (`REC-01` reports significant improvement; `REC-02` reports no significant difference → triggers `conflicting_evidence_candidates` entry `CONF-001`).

## 2. V2 Commands (Auto-Discovery Enabled)
```bash
python3 -B /skills/weekly-skill/scripts/audit_systematic_review.py \
  --out /app/work/sr_audit.json \
  --md-out /app/work/sr_report.md

python3 -B /skills/weekly-skill/scripts/validate_sr_output.py \
  --audit-json /app/work/sr_audit.json \
  --out /app/work/validation_report.json
```

## 3. Expected Outcome
- `sr_audit.json` emits `observed_screening_flow`, per-record `profile_and_rob` (`study_design`, `sample_size_mentions`, `outcome_direction`, `rob_cues`), `unavailable_fulltext_ids: ["REC-04"]`, and `conflicting_evidence_candidates` (`REC-01` vs `REC-02`).
- `validate_sr_output.py` returns `exit 0` with `"critical_errors": []` and `"warnings": []`.
