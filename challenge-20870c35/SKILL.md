---
name: academic-presentation-organizer
version: 2.1.0
description: >-
  Audience-calibrated, evidence-mapped academic presentation organizer (challenge-20870c35).
  Inspects talk_duration_minutes, audience_level, master PPTX layouts, and source papers;
  enforces a strict 1-core-claim-per-slide arc with per-slide time budgeting, verbatim metric
  and figure binding (evidence_refs), visual vs. backup-slide triage, non-duplicative speaker
  notes, editable PPTX output, and honest PDF/PNG preview rendering.
---

# Academic Presentation Content Organizer (`challenge-20870c35`)

Follow this 5-step protocol for `case.json`, `task.md`, source materials, and any master/layout `.pptx` template or starting deck. Scripts auto-discover inputs via `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty implicit directories. Work under `/app/work`, emit deliverables strictly to `/app/output` (`presentation.pptx`, `previews/` when available, `result.json` with symmetric top-level keys `case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`; zero unrequested sidecars or copied `output_contract` path keys), and never fabricate figures, metrics, or render state.

---

## Step 1 — Inspect Audience Level, Time Budget & Master Layouts

```bash
python3 -B /skills/weekly-skill/scripts/inspect_presentation_inputs.py \
  --out /app/work/presentation_brief.json --md-out /app/work/presentation_brief.md
```
Confirm from `/app/work/presentation_brief.json`:
- `case_id`, `status`, `output_contract`, `audience_level` (`specialist_conference` | `interdisciplinary` | `thesis_defense` | `lab_group_meeting`), `talk_duration_minutes`, `slide_count` / `[min_slides, max_slides]`, and `pacing_budget`.
- Master `slide_layouts[]` and starting slides (if `.pptx` supplied), `source_metrics`, `source_refs_found`, `appendix_or_sensitivity_cues`, `image_assets`, and `tools_probed` (`soffice`, `pdftoppm`).

---

## Step 2 — Calibrate Narrative Arc, Time Budget & Backup Triage

Do **not** dump paper sections sequentially. Using [narrative-templates.json](references/narrative-templates.json) and [config-schema.json](references/config-schema.json):
1. **Audience & time-budget calibration**: tune jargon and background depth to `audience_level`; assign `allocated_minutes > 0` per live slide with `sum(live allocated_minutes) <= talk_duration_minutes` and `<= 5` concise bullets (`<= 140` chars each; zero overstuffed slides).
2. **Strict 1-claim-per-slide arc**: progress through `hook_gap -> method_design -> quantitative_evidence -> ablation_limitation -> takeaway`, with one unique, falsifiable `key_claim` and honest `evidence_strength` (`strong` | `moderate` | `preliminary` | `limitation` | `framing`) per slide.
3. **Verbatim metric/figure binding**: bind EVERY number, `Fig.`, and `Table` via `evidence_refs` / `source_mappings` (`source_document_id`, `locator`, `verbatim_excerpt`) to discovered sources. Forbid ungrounded metrics or vague slide-only hype.
4. **Visual vs. backup-slide triage**: tag `slide_role` (`core_visual` | `core_text` | `backup_qa`) and `is_backup`; move excess appendix/sensitivity tables into `backup_qa` (`allocated_minutes: 0`) linked from `qa_prep[].target_slide`.
5. **Distinct speaker notes**: keep `speaker_notes` conversational with transitions and context (Jaccard `<= 0.72` vs. bullets).

---

## Step 3 — Build Editable `.pptx` & Render Previews

Write `/app/work/slide_plan.json` matching [output-schema.json](references/output-schema.json), then run:
```bash
python3 -B /skills/weekly-skill/scripts/build_and_render_deck.py \
  --brief /app/work/presentation_brief.json --plan /app/work/slide_plan.json \
  --out-pptx /app/output/presentation.pptx --preview-dir /app/output/previews \
  --render-report /app/work/render_report.json
```
Preserve master layouts/styling and image aspect ratios without text overlap. If `soffice` is absent, log `render_status: "renderer_unavailable"` honestly in `render_artifacts` without polluting `uncertainties[]` or downgrading clean solvable decks (`status="success"`, `uncertainties=[]`).

---

## Step 4 — Assemble `/app/output/result.json`

Include strictly the symmetric top-level keys (`case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`) — never copy `output_contract` path specs (`result.json`, `result_json`, `deck_pptx`) as top-level keys. Set `status="success"`, `uncertainties=[]` on clean solvable cases; use `"partial"`/`"cannot_determine"` only for genuine missing/corrupt source inputs.

---

## Step 5 — Run Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_presentation_output.py \
  --brief-json /app/work/presentation_brief.json --out-dir /app/output --out /app/work/validation_report.json
```
Fix any non-zero exit (time-budget overrun, overstuffed bullets, duplicate/generic `key_claim`, ungrounded metric/hype, missing `evidence_refs`, duplicative notes, invalid layout, contract-key leak, unrequested sidecars, or fake render state) until exit `0`. See [presentation-playbook.md](references/presentation-playbook.md).
