# Synthetic Walkthrough (`challenge-0467f5db` — Search Coverage & Omission Analysis)

> **Illustrative Only**: All identifiers, titles, and query rounds below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `input/case.json`: `case_id="SYN-COV-01"`, containing 4 synthetic known references (`REF-01`..`REF-04`, including 1 duplicate of `REF-01` -> raw 5, eligible 4) and 3 local search/import rounds:
  - `Q1` (`initial_query`): Title-only Crossref query retrieving `REF-01` and `REF-02`.
  - `Q2` (`supplemental_query`): Synonym spin yielding only `REF-01` again (`new_unique_hits=0`, `is_empty_spin=true`).
  - `IMP1` (`incremental_import`): Local organizer batch adding `REF-03`, leaving `REF-04` omitted (`time_window_truncation` / `date_cutoff` in `Q1`).

## 2. Commands (Auto-Discovers Input & Case Paths)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_coverage.py \
  --out /app/work/coverage_analysis.json \
  --md-out /app/work/coverage_report.md \
  --emit-result /app/output/result.json

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_coverage_output.py \
  --analysis-json /app/work/coverage_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
