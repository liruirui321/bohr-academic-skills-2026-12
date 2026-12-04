---
name: academic-presentation-organizer
version: 1.0.0
description: >-
  Evidence-mapped academic presentation organizer skill (challenge-20870c35).
  Inspects frozen audience/time/slide-count constraints, master/layout-based PPTX
  templates or starting decks, and source papers/figures; designs a goal-driven
  narrative arc with one key claim per slide, distinct non-duplicative speaker
  notes, slide-level source provenance, Q&A defense prep, editable PPTX output,
  and real PDF/PNG preview rendering without fabricating missing figures or results.
---

# Academic Presentation Content Organizer (`challenge-20870c35`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, source papers/materials, and any master/layout `.pptx` template or starting deck). Work under `/app/work`, write final deliverables to `/app/output` (editable `.pptx`, rendered previews when tools allow, and `result.json` with `case_id` and all `output_contract` fields), and never fabricate missing figures, metrics, or software render state.

---

## Step 1 — Inspect Constraints, Master Template/Starting Deck & Source Material

Run the presentation input inspector first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_presentation_inputs.py \
  --input-dir /input \
  --out /app/work/presentation_brief.json \
  --md-out /app/work/presentation_brief.md
```
Confirm from `/app/work/presentation_brief.json`:
- `case_id`, `output_contract`, `audience`, `presentation_goal`, `duration_minutes`, and exact `slide_count` (or `[min_slides, max_slides]`).
- Whether `/input` provides an actual master/layout `.pptx` template or an existing starting deck to adapt (inspect exact `slide_layouts[]`, placeholder types, dimensions, theme fonts, and starting slides).
- Source paper sections, figures, tables, equations, image files, and available rendering binaries (`soffice`/`libreoffice`, `pdftoppm`).

---

## Step 2 — Design Goal-Driven Narrative & Audience-Calibrated Slide Plan

Do **not** dump paper Abstract/Results sequentially into slides. Using [narrative-templates.json](references/narrative-templates.json):
1. Calibrate background depth, jargon definition, and evidence density to `audience` (e.g., group meeting vs. thesis defense vs. peer-review committee vs. conference talk) and `duration_minutes`.
2. Enforce **one unique `key_claim` per slide** tagged with `evidence_strength` (`strong` | `moderate` | `preliminary` | `limitation`).
3. Keep `on_slide_bullets` concise (`<= 5` bullets, scannable phrases), and write **distinct, non-duplicative `speaker_notes`** containing spoken transitions, pacing cues, and quantitative context not crammed onto the slide.
4. Bind every claim, figure, and number to exact `source_mappings[]` (`source_document_id`, `page`/`section`/`figure`/`table`, and `verbatim_excerpt`).
5. Prepare `qa_prep[]` anticipating likely challenges on mechanisms, baselines/controls, statistics, and limitations, referencing exact slide numbers or backup slides.

---

## Step 3 — Build or Adapt the Editable `.pptx` & Render Previews

Write `/app/work/slide_plan.json` matching [output-schema.json](references/output-schema.json), then build the editable `.pptx` and render previews:
```bash
python3 -B /skills/weekly-skill/scripts/build_and_render_deck.py \
  --brief /app/work/presentation_brief.json \
  --plan /app/work/slide_plan.json \
  --input-dir /input \
  --out-pptx /app/output/presentation.pptx \
  --preview-dir /app/output/previews \
  --render-report /app/work/render_report.json
```
- Preserve master/layout structure when a template or starting deck is provided (never strip master styling).
- Preserve image aspect ratios and leave clean margins to prevent text/figure overlap.
- Inspect rendered PDF/PNG previews (`previews/*.png`) when `soffice` + `pdftoppm` succeed; if `soffice` is absent in the container, record `renderer_unavailable` honestly in `uncertainties[]` without fabricating previews.

---

## Step 4 — Assemble `/app/output/result.json` with Slide-Level Provenance

Write `/app/output/result.json` containing:
- `case_id` and all `output_contract` fields/paths.
- `result`: `presentation_brief_summary`, `slides[]` (each with `slide_number`, `layout_name`, `key_claim`, `evidence_strength`, `on_slide_bullets`, `speaker_notes`, `figure_table_refs`, `source_mappings`), `qa_prep[]`, and `render_artifacts`.
- `evidence[]`: verbatim source excerpts supporting slide claims.
- `status`, `status_reason`, and `uncertainties[]` (missing figures, low-resolution images, unverified numbers, template/content conflicts, or missing renderer).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_presentation_output.py \
  --case-json /input/case.json \
  --brief-json /app/work/presentation_brief.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (slide count mismatch, invalid OOXML `.pptx`, missing/duplicative `speaker_notes`, ungrounded `source_mappings`, missing Q&A prep, fabricated render status, or placeholder text) until exit code `0`.

For audience framing, slide density budgets, and Q&A design rules, read [presentation-playbook.md](references/presentation-playbook.md).
