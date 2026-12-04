# Synthetic Walkthrough (`challenge-f35e4ca5` — Scientific Figure & Table Parsing)

> **Illustrative Only**: All figure files, table IDs, and values below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-FIG-01"`, specifying `organizer_supplied_scope` with 1 provided image (`artifacts/syn-fig1.png`) and 1 required literal table (`SYN-P005`), while `material.json` also mentions `Fig. 2` in text without providing pixels.
- Step 1 runs `inspect_figure_scope.py`, verifying `sha256` of `artifacts/syn-fig1.png`, extracting `SYN-P005` verbatim, and separating `Fig. 2` into `unprovided_caption_only_figures`.
- Step 2–4 parses `artifacts/syn-fig1.png` (photo/schematic -> `axes_and_units.applicable=false`), preserves `SYN-P005` verbatim, lists `Fig. 2` under `unprovided_objects_gaps`, and sets `status="answered"` because all supplied-scope items were completed.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_figure_scope.py \
  --input-dir /input --out /app/work/figure_scope_inventory.json --md-out /app/work/figure_scope_inventory.md

python3 -B /skills/weekly-skill/scripts/validate_figure_parse_output.py \
  --case-json /input/case.json --inventory-json /app/work/figure_scope_inventory.json \
  --out-dir /app/output --out /app/work/validation_report.json
```
