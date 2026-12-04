# Synthetic Walkthrough (`challenge-20870c35` — Academic Presentation Organization)

> **Illustrative Only**: All paper excerpts, template layouts, and slide plans below are 100% synthetic and do not represent any official hidden case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-PRES-01"`, `audience="review_committee"`, `duration_minutes=6`, `slide_count=3`.
- `/input/template.pptx`: 16:9 template with `Title Slide` and `Title and Content` master layouts.
- `/input/paper.md`: Short synthetic manuscript reporting a 22% latency reduction.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_presentation_inputs.py \
  --input-dir /input \
  --out /app/work/presentation_brief.json \
  --md-out /app/work/presentation_brief.md

python3 -B /skills/weekly-skill/scripts/build_and_render_deck.py \
  --brief /app/work/presentation_brief.json \
  --plan /app/work/slide_plan.json \
  --input-dir /input \
  --out-pptx /app/output/presentation.pptx \
  --preview-dir /app/output/previews \
  --render-report /app/work/render_report.json

python3 -B /skills/weekly-skill/scripts/validate_presentation_output.py \
  --case-json /input/case.json \
  --brief-json /app/work/presentation_brief.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
