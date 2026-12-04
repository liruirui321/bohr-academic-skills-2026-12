---
name: academic-paper-writing-grounded
version: 2.0.0
description: >-
  Source-grounded academic paper writing and revision skill (challenge-308a6fdc,
  Writing 01, V2). Auto-discovers heterogeneous research materials (.txt/.md/.json/
  .csv/.bib/.tex/.docx/.pdf), generates an IMRaD section scaffold, preserves numbers/
  units/sample sizes/DOIs/locked spans via deterministic fact-preservation checking,
  and packages /app/output/result.json honoring live output_contract without validator deadlocks.
---

# 学术论文写作 | Academic Paper Writing (`challenge-308a6fdc` V2)

Follow this **4-step deterministic pipeline** to produce an editable, source-grounded academic manuscript at **`/app/output/result.json`** (plus `/app/output/manuscript.md` or requested file paths), preserving `case_id` and dynamically honoring every field in the live `output_contract`.

> **Four Non-Negotiable Rules / 四大铁律**:
> 1. **写得实 (Fact-Grounded)**: Every number, unit, sample size (`n`), statistical value (`P`, CI, SD), figure/table label, and conclusion MUST trace to indexed materials. Never invent missing values.
> 2. **引得对 (Citation & DOI Fidelity)**: Every inline citation and DOI MUST match supplied bibliographic records—no decorative citations or fabricated DOIs.
> 3. **全得起来 (IMRaD & Gap Transparency)**: Map available inputs to `Abstract`, `Methods`, `Results`, `Discussion`, `Conclusion`, `References`, and `Declarations`. If source materials lack a section, mark it in `uncertainties[]` and `missing_sections_or_fields[]` instead of fabricating.
> 4. **改得动 (Editable & Locked-Span Safe)**: Preserve `[LOCKED]`/`【锁定】` spans verbatim, keep heading hierarchy clean, and avoid causal overclaims on observational data or AI-writing clichés.

---

## Step 1 — Auto-Discover Materials & Build IMRaD Scaffold (~1s)

Run the V2 material indexer & IMRaD scaffold generator (auto-discovers `/input`, `/app/input`, `./input`; tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_index_materials.py \
  --out /app/work/material_index.json \
  --md-out /app/work/material_index.md
```
Inspect `/app/work/material_index.json` for:
- `case_id`, `task_instruction`, and live `output_contract` keys/paths;
- `imrad_scaffold[]`: section-by-section readiness (`grounded_ready` vs. `missing_input`) mapped to `material_id#Bxx`;
- `fact_registry` (`numbers_and_units`, `sample_sizes`, `dois`, `figure_table_labels`, `inline_citations`), `bib_entries[]`, `locked_spans[]`, `observational_design_detected`, and `conflicts_and_gaps`.

---

## Step 2 — Draft / Revise Editable Manuscript Under Three-Way Alignment

Save your clean, directly editable manuscript to `/app/work/draft_manuscript.md` (or `.tex` if LaTeX is requested) and optional provenance metadata to `/app/work/writing_meta.json`:
1. **Material <-> Text**: Ground every numerical/unit claim in `material_id#Bxx` inside `evidence_map[]`.
2. **Design <-> Claim Scope**: When `observational_design_detected` is `true`, use correlational/associational phrasing—never escalate to causal proof claims.
3. **Locked Spans**: Keep every `[LOCKED]` / `【锁定】` span verbatim.
4. **Natural Academic Register**: Avoid stacked symmetric clichés (`不是X而是Y`), hollow uplift endings, and hype adjectives.

---

## Step 3 — Check Fact Preservation & Package Live Output Contract (<1s)

Run the `<1s` fact-preservation check and dynamic contract assembler:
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
*(Pass `--meta /app/work/writing_meta.json` if created.)* This writes `/app/output/manuscript.md` (or requested file) and `/app/output/result.json` with `case_id`, `deliverable`, `preserved_facts`, `evidence_map`, `change_log`, `status`, `uncertainties`, plus any additional `output_contract` fields.

---

## Step 4 — Non-Deadlocking Validation & Clean Termination

Run the V2 validator once after finalizing `/app/output/result.json`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_writing_output.py \
  --index /app/work/material_index.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Review `warnings[]`—fix any genuine ungrounded DOI, broken locked span, or missing conflict note in **at most one quick polish pass**, then finish immediately. Never loop on cosmetic warnings.
- **Exit 1 (`critical_errors` non-empty)**: Only triggers for missing/invalid `result.json`, empty deliverable text, `case_id` mismatch (when present), missing `output_contract` field/file, or unreplaced placeholder (`TODO`/`TBD`/`FIXME`). Fix and re-run once.

---

## Status Machine & Contract Reference

| `status.code` | Condition | Required Disclosure |
| --- | --- | --- |
| `success` | All requested sections grounded, zero unresolved material conflicts | Full `evidence_map[]` + `preserved_facts` + `change_log[]` |
| `partial` | Missing section inputs or cross-file conflicts (e.g., mismatched `n`) | Grounded sections + `uncertainties[]` + `missing_sections_or_fields[]` |
| `unable_to_determine` | Core input materials empty or mutually contradictory | State exact missing/conflicting sources in `status.reason` |
| `refused` / `failed` | Fabricated DOI/data requested or input corrupted | Cite integrity rule or exact parse error |

### Dynamic `output_contract` Mapping / 动态输出契约对齐
| Required Output Key | Source in `result.json` | Fallback / Boundary Rule |
| --- | --- | --- |
| `case_id` | Top-level `case_id` | Copied verbatim from `case.json` when present |
| `deliverable` | `{format, file_path, text, sections_present}` | Mirrors `/app/output/manuscript.md` (or `.tex`) |
| `preserved_facts` | `{numbers_and_units, citations_verified, locked_spans_preserved}` | Verified by `check_fact_preservation.py` |
| `evidence_map` / `change_log` | Claim-to-`material_id#Bxx` & edit records | Explicit `requires_human_review` flags |

- Details: [references/academic-writing-playbook.md](references/academic-writing-playbook.md), [references/output-schema.json](references/output-schema.json), and [references/config-schema.json](references/config-schema.json).

---

## Fast Execution Guardrails / 高效执行约束
1. Run `audit_and_index_materials.py` -> write `/app/work/draft_manuscript.md` -> run `check_fact_preservation.py` + `build_result_contract.py` -> run `validate_writing_output.py` once.
2. Terminate cleanly as soon as `valid: true` (`critical_errors == []`).
