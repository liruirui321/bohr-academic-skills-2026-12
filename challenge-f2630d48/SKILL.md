---
name: scientific-figure-text-bilingual-editor
version: 2.0.0
description: >-
  Scientific figure text correction, scientific symbol normalization, and
  bilingual (ZH/EN) typography layout skill (challenge-f2630d48, G04).
  Auto-discovers input directories, enforces strict language-version locking
  and non-target pixel invariance, applies atomic unit/CJK wrapping with
  collision checks, and emits figure.png, labels_check.json, and symmetric
  result.json with zero unrequested sidecars.
---

# Scientific Figure Text Correction & Bilingual Typography (G04)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only directories (e.g., `.DS_Store`). Work under `/app/work`, deliver `/app/output/figure.png`, `/app/output/labels_check.json`, and symmetric `/app/output/result.json` (zero unrequested sidecars in `/app/output/`), and never drop scientific qualifiers or violate language locks.

---

## Step 1 — Inspect Inputs, Language Policy, Font Rules & Terms

```bash
python3 -B /skills/weekly-skill/scripts/inspect_text_figure_case.py \
  --out /app/work/inspection.json \
  --write-plan /app/work/edit_plan.json
```
Verify in `/app/work/inspection.json`:
- `case_id`, `output_contract` (`figure.png`, `labels_check.json`), and canvas dimensions/orientation of `original.png` (or SVG);
- `font_rules.json` (CJK/Latin font families, `min_font_size`, `max_font_size`, `padding_px`) and `terms.json` glossary pairs;
- Strict `language_policy` (`zh`, `en`, `bilingual`, or `preserve_original`)—**never translate an English figure to Chinese merely because `task.md` is in Chinese, and never emit unrequested extra language versions**.

---

## Step 2 — Populate Verified `/app/work/edit_plan.json`

Inspect `original.png` (or SVG `<text>` inventory) together with `task.md` and `terms.json`. Populate `patches[]` in `/app/work/edit_plan.json`:
- Each patch carries `id`, `action` (`replace` | `translate` | `delete`), `original_text`, `target_text` (retaining 100% of scientific symbols, units like `μm`/`°C`/`±`, and qualifiers—never truncate to fit), and `bbox` `[x1, y1, x2, y2]` (plus optional `required_symbols` / `required_qualifiers`).
- Confirm all non-target shapes, arrows, colors, and untouched labels lie strictly outside every patch `bbox`.

---

## Step 3 — Apply Surgical Text Edits, Reflow & Non-Target Lock

### Path A — Deterministic Localized Patching + Typography Reflow (`PIL` / `SVG`)
```bash
python3 -B /skills/weekly-skill/scripts/apply_text_and_bilingual_layout.py \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output
```
This script samples surrounding border background cleanly, selects CJK/Latin-aware fonts honoring `font_rules.json`, wraps mixed CJK/units atomically (never splitting `37°C` or `100 μm`), auto-fits font size inside `bbox`, bit-locks 100% of pixels outside `patches[].bbox`, keeps intermediate `.svg` out of `/app/output/`, and writes `figure.png`, `labels_check.json`, and symmetric `result.json`.

### Path B — Image-Editing Fallback (Dense In-Scene Diagrams)
Only when `capability_scope.json` explicitly authorizes a generative image editor and whole-diagram redrawing is required, lock `terms.json` and exact target strings first, preserve all non-target structures/arrows, inspect `figure.png`, and generate honest `labels_check.json` + `result.json` without fabricating checks.

---

## Step 4 — Run 10-Point Typography, Collision & Contract Audit

```bash
python3 -B /skills/weekly-skill/scripts/audit_text_figure_output.py \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Resolve any non-zero exit (unfixed typo, missing symbol/unit, dropped qualifier, language drift, non-target pixel drift, bbox collision/overflow, unrequested sidecars, copied path-spec keys, or contract errors) until exit code `0`. Visually inspect `/app/output/figure.png` before finishing.

For typography formulas and font matrices, see [bilingual-typography-playbook.md](references/bilingual-typography-playbook.md).
