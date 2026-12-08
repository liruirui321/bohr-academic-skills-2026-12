---
name: academic-paper-writing-grounded
version: 2.2.0
description: >-
  Source-grounded academic paper writing & IMRaD audit skill (challenge-308a6fdc,
  Writing 01). Auto-discovers input paths, enforces IMRaD coherence (Methods ==
  Results == Tables == Abstract == Conclusions), conserves statistical facts
  (±, %, p, CI, n, units) and [LOCKED] spans, grounds ethics/funding/data/limitations
  without fabrication, and delivers symmetric result.json.
---

# 学术论文写作 | Academic Paper Writing (`challenge-308a6fdc`)

Follow this **4-step deterministic pipeline** to deliver a submission-ready IMRaD manuscript at **`/app/output/result.json`** (plus `/app/output/manuscript.md` or exact `output_contract` paths), preserving `case_id` and symmetric top-level JSON keys.

> **Core Rules / 四大铁律**:
> 1. **写得实 (Statistical & Unit Conservation)**: Every number, `±` SD/SEM, `%`, `p`-value, `95% CI`, `OR/HR`, `n`, unit, and table entry MUST trace verbatim to source materials (`evidence[]`/`evidence_map[]`). Never invent missing figures.
> 2. **前后一致 (IMRaD Coherence)**: Methods variables, sample sizes, and comparators MUST match Results prose/tables, Abstract metrics, and Conclusions—zero contradiction or silent rounding drift (e.g., `84.3%` vs `84%`).
> 3. **引得对 & 声明实 (Citation & Declaration Honesty)**: Match every inline citation/DOI to supplied records. Ground ethics/IRB IDs, funding, data availability, and study limitations strictly to sources; flag genuine missing items instead of fabricating.
> 4. **改得动 (Editable & Scoped)**: Preserve `[LOCKED]`/`【锁定】` spans verbatim, keep clean IMRaD hierarchy, use associational language on observational cohorts, and eliminate AI meta-narration or hollow closings.

## Step 1 — Index Materials & Audit IMRaD Parity (~1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_index_materials.py \
  --out /app/work/material_index.json \
  --md-out /app/work/material_index.md
```
Auto-discovers `[explicit, /input, /app/input, ./input, ./materials, .]`. Inspect `imrad_scaffold[]`, `fact_registry`, `bib_entries[]`, `locked_spans[]`, `missing_study_elements[]`, and `conflicts_and_gaps.cross_section_inconsistencies`.

## Step 2 — Draft Cohesive, Submission-Ready IMRaD Manuscript

Write clean, directly editable prose to `/app/work/draft_manuscript.md` (or `.tex` if requested):
- Align Methods cohorts/variables/tests with Results prose/tables, Abstract headline metrics, and Conclusions.
- Conserve exact `±`, `%`, `p`, `CI`, `n`, and units; bind claims to `material_id#Bxx` in `evidence[]`/`evidence_map[]`.
- Preserve `[LOCKED]` spans verbatim; state verified ethics/IRB, funding, data availability, and limitations explicitly.
- Keep `status.code="success"` and `uncertainties=[]` on clean solvable cases; use `"partial"` only for genuine conflicts, missing required fields, or unreadable PDFs.

## Step 3 — Check Facts & Assemble Symmetric Contract (<1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/check_fact_preservation.py \
  --index /app/work/material_index.json --draft /app/work/draft_manuscript.md \
  --out /app/work/fact_preservation_report.json

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_result_contract.py \
  --index /app/work/material_index.json --draft /app/work/draft_manuscript.md --out-dir /app/output
```
Verify `cross_section_consistent: true`, `ungrounded_numbers == []`, `unverified_dois == []`, `broken_locked_spans == []`. `build_result_contract.py` preserves existing `result.json` unless `--force` is passed. Never emit unrequested sidecars.

## Step 4 — Non-Deadlocking Validation & Clean Finish

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_writing_output.py \
  --index /app/work/material_index.json --out-dir /app/output --report /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Fix any advisory `warnings[]` (numeric/± drift, unverified DOI, broken locked span) in at most one quick polish pass, then finish cleanly.
- **Exit 1 (`critical_errors` non-empty)**: Only fires for missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` field/file, or `TODO`/`TBD`/`FIXME` placeholders.

## Reference & Symmetric Contract Summary

| Output Key | Requirement | Reference |
| --- | --- | --- |
| `case_id` & `deliverable` | Exact `case_id`, editable `text`, `sections_present` | [output-schema.json](references/output-schema.json) |
| `preserved_facts` | Conserved `±`/`%`/`p`/`CI`/`n`, DOIs, `cross_section_consistent` | [academic-writing-playbook.md](references/academic-writing-playbook.md) |
| `evidence_map` & `evidence` | Verbatim source excerpts + `material_id#Bxx` locators | [config-schema.json](references/config-schema.json) |
| `change_log`, `status`, `uncertainties` | Symmetric top-level keys across clean & trap cases (`[]` when clean) | Zero unrequested sidecars |
