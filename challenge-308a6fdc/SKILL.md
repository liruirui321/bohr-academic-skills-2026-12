---
name: academic-paper-writing-grounded
version: 1.0.0
description: >-
  Source-grounded academic paper writing and revision skill (challenge-308a6fdc,
  Writing 01). Indexes heterogeneous research materials, aligns numbers/units/sample
  sizes/captions/citations across draft and sources, flags gaps and conflicts instead
  of fabricating missing data, and delivers an editable manuscript plus traceable
  preserved_facts, evidence_map, and change_log under output-contract.
---

# Academic Paper Writing: Complete Deliverable with Source Provenance (`challenge-308a6fdc`)

Produce an **editable, publication-ready academic manuscript or section deliverable** strictly grounded in supplied research materials and bibliographic records—never inventing numbers, DOIs, sample sizes, captions, or references.

> **Four Non-Negotiable Rules**:
> 1. **写得实 (Fact-Grounded)**: Every number, unit, sample size (`n`), statistical value (`P`, CI, SD/SEM), figure caption, and conclusion MUST trace to an indexed input material. Never fill missing values from model memory.
> 2. **引得对 (Accurate Citations & DOIs)**: Every inline citation and bibliography entry MUST match supplied reference metadata (authors, year, journal, volume/pages, DOI) and genuinely support the exact claim it backs.
> 3. **全得起来 (Structural & Declaration Completeness)**: Fulfill all discipline/journal sections and declarations (`Abstract`, `Methods`, `Results`, `Discussion`, `Conclusion`, `References`, `Data/Ethics/COI`)—if source material lacks a required element, **explicitly mark it in `uncertainties` and `missing_fields`** rather than fabricating it.
> 4. **改得动 (Editable & Traceable)**: Preserve heading hierarchy, figure/table numbering, citation format, and locked spans; output clean editable Markdown/LaTeX plus `preserved_facts`, `evidence_map`, and `change_log`.

---

## 1. Execution Pipeline (5 Steps)

### Step 1 — Audit Input Contract, Task & Research Materials
Run the zero-dependency material indexer on `/input` (or your case directory):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_index_materials.py \
  --input-dir /input \
  --out /app/work/material_index.json \
  --md-out /app/work/material_index.md
```
Inspect `/app/work/material_index.json` for:
- `case_id`, `task_instruction`, `output_contract` fields and required output paths;
- `materials[]`: indexed `.txt`, `.md`, `.json`, `.csv`, `.tsv`, `.bib`, `.ris`, `.tex`, `.docx`, `.pdf` files with SHA256 and numbered blocks (`material_id#B01`);
- `fact_registry`: extracted `numbers_and_units`, `sample_sizes`, `stat_values`, `figure_table_labels`, `bib_entries`, and `inline_citations`;
- `conflicts_and_gaps`: cross-material discrepancies (e.g. mismatched `n` or units across files), missing captions, orphan citations, and missing section inputs.

### Step 2 — Resolve Constraints, Audience, Genre & Locked Spans
Read `/input/task.md`, `/input/case.json`, and [references/academic-writing-playbook.md](references/academic-writing-playbook.md):
- Identify target language (`zh` / `en` / bilingual), genre (full IMRaD paper, Methods+Results, grant draft, review, or revision), citation style (`[N]`, `(Author, Year)`, or `\cite{key}`), word/character bounds, and any `[LOCKED]` / `【锁定】` spans.
- Apply runtime preferences in [references/config-schema.json](references/config-schema.json).

### Step 3 — Draft / Revise Editable Manuscript Under Three-Way Alignment
Draft the complete, directly editable manuscript (save to `/app/work/draft_manuscript.md` or `.tex` if LaTeX is requested) following three-way alignment:
1. **Material <-> Text**: Every quantitative claim cites its exact `material_id#block` in `evidence_map`.
2. **Figure/Table <-> Text**: Every `Fig. N` / `Table N` mention matches caption terms, units, error-bar definitions, and significance markers; never turn a non-significant trend into a significant/causal claim.
3. **Claim <-> Reference**: Every citation backs a specific claim within that reference's actual scope—no decorative citations, no unverified DOIs, no secondary-citation disguise.
4. **Natural Academic Register**: Avoid AI-writing clichés (stacked symmetric pairs `不是X而是Y`, triple parallelism, hollow uplift closings, hype adjectives `"groundbreaking/完美解决"`).

### Step 4 — Build Contract-Compliant Deliverables (`/app/output/result.json`)
Run the contract builder to package the editable manuscript, `preserved_facts`, `evidence_map`, `change_log`, `status`, and `uncertainties` into `/app/output/result.json` (plus any file path requested by `output_contract`, e.g. `/app/output/manuscript.md`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_result_contract.py \
  --case-json /input/case.json \
  --index /app/work/material_index.json \
  --draft /app/work/draft_manuscript.md \
  --meta /app/work/writing_meta.json \
  --out-dir /app/output
```

### Step 5 — Run 10-Point Deterministic Validation Before Finalizing
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_writing_output.py \
  --case-json /input/case.json \
  --index /app/work/material_index.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
Resolve every `errors[]` item (unverified number, fabricated DOI/citation, outline-only stub, causal escalation on observational material, missing `output_contract` key, or unflagged conflict/gap) until exit code `0`. Output both `/app/output/result.json` and the clean JSON summary in your final response.

---

## 2. Status Machine & Exception Handling

| `status.code` | Trigger Condition | Required Action |
| --- | --- | --- |
| `success` | All required sections grounded, no unresolved material conflicts, validator `exit 0` | Emit complete deliverable + `evidence_map` + `preserved_facts` + `change_log` |
| `partial` | Some sections/captions/full-texts missing or cross-file conflict requires author confirmation | Deliver grounded sections cleanly; mark missing/conflicting items explicitly in `uncertainties` & `needs_human_review` |
| `unable_to_determine` | Core manuscript/materials empty or mutually contradictory without tie-breaker | Do NOT guess; list exact missing/conflicting sources in `status.reason` |
| `refused` | Task requests fabricated data, fake DOIs, or tampering with locked/factual records | Refuse clearly with exact integrity rule violated |
| `failed` | Input JSON/files corrupted or unreadable | Report exact file path and parse error |
