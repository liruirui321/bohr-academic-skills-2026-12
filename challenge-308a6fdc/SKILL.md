---
name: academic-paper-writing-grounded
version: 2.1.0
description: >-
  Source-grounded academic paper writing & IMRaD audit skill (challenge-308a6fdc,
  Writing 01). Auto-discovers heterogeneous inputs, checks cross-section numeric
  consistency (Abstract == Results == Conclusion == Table), grounds every figure,
  statistical test, baseline, and DOI verbatim to /input evidence[], flags missing
  study fields instead of fabricating, and outputs clean /app/output/result.json.
---

# 学术论文写作 | Academic Paper Writing (`challenge-308a6fdc`)

Follow this **4-step deterministic pipeline** to deliver a submission-ready IMRaD manuscript at **`/app/output/result.json`** (and `/app/output/manuscript.md` or contract paths) preserving `case_id` and all `output_contract` fields.

> **Core Rules / 四大铁律**:
> 1. **写得实 (Verbatim Grounding)**: Every numerical figure, unit, sample size (`n`), statistical test (`P`, `CI`, `OR`, `SD`), baseline comparison, and table entry MUST ground to `/input` (`evidence[]`). Never invent missing figures.
> 2. **前后一致 (Cross-Section Numeric Consistency)**: Abstract metrics == Results prose metrics == Conclusion claims == Table summary metrics—zero internal contradiction or silent rounding drift (e.g. `78.1%` vs `78%`).
> 3. **引得对 & 缺项透明 (Citation & Gap Honesty)**: Match every inline citation/DOI to supplied records. Explicitly flag missing ethics approval, baselines, or study parameters in `uncertainties[]` and `missing_sections_or_fields[]` instead of fabricating.
> 4. **改得动 (Editable & Design-Scoped)**: Preserve `[LOCKED]`/`【锁定】` spans verbatim, keep clean IMRaD hierarchy, avoid causal overclaims on observational data, and avoid AI-writing clichés.

## Step 1 — Index Materials & Audit Cross-Section Consistency (~1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_index_materials.py \
  --out /app/work/material_index.json \
  --md-out /app/work/material_index.md
```
Inspect `material_index.json` for `case_id`, `output_contract`, `imrad_scaffold[]`, `fact_registry`, `bib_entries[]`, `locked_spans[]`, `missing_study_elements[]`, and `conflicts_and_gaps.cross_section_inconsistencies`.

## Step 2 — Draft Submission-Ready IMRaD Manuscript

Write clean, directly editable prose to `/app/work/draft_manuscript.md` (or `.tex` if requested):
- Keep every metric identical across `Abstract`, `Results`, `Conclusion`, and `Table` summaries.
- Tie every quantitative claim and baseline comparison to `material_id#Bxx` in `evidence[]`/`evidence_map[]`.
- Use associational phrasing when `observational_design_detected` is `true`; keep `[LOCKED]` spans verbatim.
- Explicitly note missing parameters, ethics IDs, or baselines rather than guessing defaults.

## Step 3 — Verify Fact Preservation, Cross-Section Parity & Contract (<1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/check_fact_preservation.py \
  --index /app/work/material_index.json \
  --draft /app/work/draft_manuscript.md \
  --out /app/work/fact_preservation_report.json

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_result_contract.py \
  --index /app/work/material_index.json \
  --draft /app/work/draft_manuscript.md \
  --out-dir /app/output
```
Verify `cross_section_consistent: true`, `ungrounded_numbers == []`, `unverified_dois == []`, and `broken_locked_spans == []`. Only emit requested deliverables into `/app/output/`.

## Step 4 — Non-Deadlocking Validation & Clean Termination

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_writing_output.py \
  --index /app/work/material_index.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Fix any genuine numeric drift, ungrounded DOI, or broken locked span in at most one quick polish pass, then finish cleanly. Keep `status.code="success"` on clean solvable cases; use `"partial"` only when conflicts, cross-section drift, unreadable PDFs, or missing critical elements remain.
- **Exit 1 (`critical_errors` non-empty)**: Only fires for missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` field/file, or `TODO`/`TBD`/`FIXME` placeholders.

## Reference & Contract Summary

| Output Key | Requirement | Details |
| --- | --- | --- |
| `case_id` & `deliverable` | Exact `case_id`, editable `text`, `sections_present` | [output-schema.json](references/output-schema.json) |
| `preserved_facts` | Grounded numbers/units, verified DOIs, `cross_section_consistent` | [academic-writing-playbook.md](references/academic-writing-playbook.md) |
| `evidence[]` & `evidence_map[]` | Verbatim `/input` excerpts + `material_id#Bxx` locators | [config-schema.json](references/config-schema.json) |
| `status` & `uncertainties[]` | `"success"` on clean solvable bundles; `"partial"` on conflicts/gaps | Never emit unrequested sidecars |
