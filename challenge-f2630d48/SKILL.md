---
name: scientific-figure-text-bilingual-editor
version: 2.1.0
description: >-
  Scientific figure text correction, scientific typography normalization, and
  bilingual (ZH/EN) layout skill (challenge-f2630d48, G04). Auto-discovers
  inputs, guards against corrupt JSON/XML/PNG, enforces CJK font stacks,
  0.55*em/1.0*em width & overlap checks, pixel invariance, and symmetric
  result.json with synced EN/ZH tables and diff traces.
---

# Scientific Figure Text Correction & Bilingual Typography (G04)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only directories (e.g., `.DS_Store`). Work under `/app/work`, deliver `/app/output/figure.png`, `/app/output/labels_check.json`, and symmetric `/app/output/result.json` (zero unrequested sidecars in `/app/output/`), and never drop scientific qualifiers or violate language locks.

---

## Step 1 — Inspect Inputs, Typography Diagnostics, Font Rules & Terms

```bash
python3 -B /skills/weekly-skill/scripts/inspect_text_figure_case.py \
  --out /app/work/inspection.json \
  --write-plan /app/work/edit_plan.json
```
Verify in `/app/work/inspection.json`:
- `case_id`, `corrupt_inputs`, `output_contract` (`figure.png`, `labels_check.json`), and canvas/SVG DOM dimensions;
- `typography_diagnostics` (unit spacing `10mg/mL`, mixed CJK/ASCII spacing, full/half-width punctuation, hyphen vs `–`/`−`, glossary drift vs `terms.json`, CJK font-stack gaps vs English-only `Helvetica`);
- `svg_dom` estimated string widths (`0.55*em` ASCII / `1.0*em` CJK) vs `textLength`/margins and text-to-element overlaps;
- Strict `language_policy` (`zh`, `en`, `bilingual`, or `preserve_original`)—**never translate an English figure to Chinese merely because `task.md` is in Chinese**.

---

## Step 2 — Populate Verified `/app/work/edit_plan.json`

Inspect `original.png` or `original.svg` `<text>` inventory alongside `task.md` and `terms.json`. Populate `patches[]`:
- Each patch carries `id`, `action` (`replace` | `translate` | `normalize` | `delete`), `original_text`, `target_text` (100% of symbols, units like `μm`/`°C`/`±`, and qualifiers retained—never truncate), and `bbox` `[x1, y1, x2, y2]` (plus `required_symbols` / `required_qualifiers` and optional `normalize_typography`).
- Confirm non-target shapes, arrows, colors, and untouched labels remain outside every patch `bbox` (or untouched SVG DOM nodes).

---

## Step 3 — Apply Surgical Text Edits, Reflow & Synced EN/ZH Tables

### Path A — Deterministic Localized Patching + Bilingual SVG/Raster Reflow
```bash
python3 -B /skills/weekly-skill/scripts/apply_text_and_bilingual_layout.py \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output
```
Applies typography normalization (`10 mg/mL`, CJK/ASCII spacing, punctuation width, `–`/`−`), guarantees CJK fallback stacks (`Noto Sans CJK SC, SimSun, Arial Unicode MS, Arial`), wraps mixed CJK/units atomically via `<tspan>` or Pillow reflow, auto-renders SVG fallback via `rsvg-convert`/`inkscape`/Pillow, emits `bilingual_terms_table.json` & `typography_diff_trace.json` under `/app/work`, and writes `figure.png`, `labels_check.json`, and `result.json`.

### Path B — Image-Editing Fallback (Dense In-Scene Diagrams)
Only when `capability_scope.json` explicitly authorizes a generative image editor and whole-diagram redrawing is required, lock `terms.json` and exact target strings first, preserve all non-target structures/arrows, and generate honest `labels_check.json` + `result.json` without fabricating `fits_bbox`.

---

## Step 4 — Run 13-Point Typography, Anti-Dishonesty & Contract Audit

```bash
python3 -B /skills/weekly-skill/scripts/audit_text_figure_output.py \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Resolve any non-zero exit (corrupt input, dishonest `fits_bbox`/truncation, CJK font-stack gap, SVG overflow/overlap, missing symbol/qualifier, glossary drift, language drift, pixel drift, collision, unrequested sidecars, or contract errors) until exit code `0`. Visually inspect `/app/output/figure.png` before finishing.

For typography formulas and font matrices, see [bilingual-typography-playbook.md](references/bilingual-typography-playbook.md).