---
name: scientific-figure-text-bilingual-editor
version: 1.0.0
description: >-
  Scientific figure text correction, scientific symbol normalization, and
  bilingual (ZH/EN) typography layout skill (challenge-f2630d48, G04). Enforces
  strict language-version locking, exact symbol/unit/formula edits, localized
  non-destructive raster/SVG text reflow with collision checking, and delivers
  figure.png, labels_check.json, and result.json.
---

# Scientific Figure Text Correction & Bilingual Typography (G04)

Follow this 4-step workflow for every case (`/input/case.json`, `/input/original.png` or SVG, `/input/font_rules.json`, optional `/input/terms.json`, `/input/capability_scope.json`, `/input/task.md`). Deliver real modified `figure.png`, `labels_check.json`, and `/app/output/result.json`.

---

## Step 1 — Inspect Case Inputs, Language Policy, Font Rules, and Terms

Run the inspector into `/app/work/inspection.json`:
```bash
python3 /skills/weekly-skill/scripts/inspect_text_figure_case.py \
  --case-json /input/case.json \
  --out /app/work/inspection.json
```
Extract and lock:
- `case_id`, `output_contract` (`figure.png`, `labels_check.json`), and canvas size/orientation of `original.png` (or SVG);
- `font_rules.json` (required CJK/Latin font families, min/max font sizes, line spacing);
- `terms.json` (verified Chinese/English glossary pairs if provided);
- Strict target language policy (`zh` vs `en` vs `bilingual`)—**NEVER translate an English figure into Chinese just because `task.md` is written in Chinese**, and **NEVER add unsolicited extra language versions**.

---

## Step 2 — Build Verified Edit Plan & Protect Non-Target Graphics

Inspect `original.png` (visually or via vector `<text>` inventory) together with `task.md` and `terms.json`. Build `/app/work/edit_plan.json` specifying every target label/patch cleanly:
- Each patch entry carries `id`, `action` (`replace` | `translate` | `delete`), `original_text`, `target_text` (preserving 100% of scientific qualifiers—never truncate concepts to fit), and `bbox` `[x1, y1, x2, y2]` (for raster `.png` inputs).
- Confirm that all non-target shapes, arrows, icons, colors, and untouched labels lie strictly outside every `bbox`.

---

## Step 3 — Apply Surgical Raster / SVG Text Edits, Reflow & Verification

### Path A — Localized Deterministic Patching + Typography Reflow (`PIL` / `SVG`)
Run the layout applier to cleanly replace target text without altering surrounding graphics:
```bash
python3 /skills/weekly-skill/scripts/apply_text_and_bilingual_layout.py \
  --case-json /input/case.json \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output
```
This script:
1. Samples surrounding border pixels cleanly around each `bbox` (preserving panel background gradient/tint) when editing `original.png`, or updates `<text>`/`<tspan>` directly when SVG;
2. Resolves CJK + Latin TrueType fonts honoring `font_rules.json`;
3. Wraps long titles/labels cleanly by word/CJK character boundaries and auto-fits font size so every label fits comfortably inside `bbox` with padding and zero overlapping text boxes or canvas clipping;
4. Writes `/app/output/figure.png`, `/app/output/labels_check.json`, and `/app/output/result.json`.

### Path B — Image-Editing Tool Fallback (Complex In-Scene Dense Edits)
When `capability_scope.json` explicitly authorizes a generative image editor and whole-diagram bilingual redrawing is cleaner than coordinate patching, lock the verified `terms.json` + exact strings first, invoke the editor with strict non-target structure/arrow preservation, inspect the generated `figure.png`, and still generate `labels_check.json` + `result.json` cleanly without fabricating OCR/checks.

---

## Step 4 — Run 10-Point Typography, Collision & Contract Audit

```bash
python3 /skills/weekly-skill/scripts/audit_text_figure_output.py \
  --case-json /input/case.json \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Resolve any non-zero exit (unfixed source typo, missing scientific symbol/unit, dropped qualifier, language drift, bounding-box collision, canvas overflow, corrupted `figure.png`, or missing `labels_check.json`/`result.json` contract fields) until exit code `0`. Visually inspect `/app/output/figure.png` before final completion.

For typography formulas and CJK/Latin font matrices, see [bilingual-typography-playbook.md](references/bilingual-typography-playbook.md).
