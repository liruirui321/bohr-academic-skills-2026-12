---
name: intro-related-work-writer
version: 1.0.0
description: >-
  Source-grounded Introduction & Related Work academic writing skill (product-arena-04-4b82ad21,
  Writing 08). Inventories supplied literature, method notes, and figure/table anchors;
  eliminates empty cliché openers; groups related works by technical route and comparison
  dimensions rather than chronological summaries; derives research gaps from cited
  limitations; binds every contribution 1-to-1 to verified source anchors; and blocks
  hallucinated citations or unsupported scope claims.
---

# Introduction & Related Work Writer (`product-arena-04-4b82ad21`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, supplied literature/BibTeX libraries, method notes, result tables, or existing drafts). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate citations or experimental claims.

---

## Step 1 — Inventory Literature, Anchors & Draft Clichés

Run the zero-dependency auditor first:
```bash
python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --input-dir /input \
  --out /app/work/intro_audit.json
```
Confirm from `/app/work/intro_audit.json`:
- `supplied_references[]` (`supplied_ref_count`, `library_empty`). If the library is empty or missing fulltexts, record honestly in `uncertainties[]`—never invent references from memory.
- `method_and_result_anchors[]` (actual Sections, Figures, Tables, Equations, and measured results available for contribution alignment).
- `cliches_detected_in_input_draft[]` and `dangling_keys_in_input_draft[]`.

---

## Step 2 — Ground Background & Group Related Work by Route (立得住 · 分得清)

1. **`research_background`**: State the concrete scientific/engineering problem, technical constraints, and why existing capability hits a ceiling now. **Never** open with filler clichés (*"近年来受到广泛关注"*, *"In recent years, ... has attracted widespread attention"*).
2. **`related_work_groups[]`**: Group literature by `problem_setting`, `method_route`, `data_and_evaluation`, or `compute_or_assumption_tradeoff` (see [cliche-and-structure-rules.json](references/cliche-and-structure-rules.json)). Compare works within each group on assumptions, evaluation protocols, and tradeoffs—never write chronological one-paper-per-sentence summaries.

---

## Step 3 — Derive Evidence-Backed Gaps & Bind Contributions (说得实 · 对得上)

1. **`research_gaps[]`**: Derive each gap directly from `supporting_ref_ids[]` (`shared_limitation`, `uncovered_regime`, `conflicting_findings`) and state `how_this_work_addresses`. If a gap relies on an unverified author hypothesis, mark `basis_type: "author_judgment"` and log it in `uncertainties[]`.
2. **`contributions[]`**: Compress methods and verified results into concise contribution items, each bound to a real `method_or_result_anchor` (e.g., `Section 3.1`, `Table 2`, `Fig. 3`) with `anchor_verified_in_source: true/false`. Never exaggerate beyond tested datasets or metrics.

---

## Step 4 — Draft Editable Manuscript & Assemble `/app/output/result.json`

Write `/app/output/result.json` (plus any editable `.md`/`.tex` file required by `output_contract` or `draft_sections.output_file`) with:
- `case_id` and all `output_contract` fields.
- `result`: `draft_sections` (`introduction_text`, `related_work_text`), `research_background`, `related_work_groups`, `research_gaps`, `contributions`, `citation_coverage_audit`.
- `evidence[]` (verbatim excerpts grounded in `/input`), `status`, `status_reason`, `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_intro_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/intro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (cliché opener detected, ungrouped related work, unsupported gap without `supporting_ref_ids`, hallucinated citation key not in `supplied_references`, ungrounded `verbatim_excerpt`, or placeholder text) until exit code `0`.

For grouping dimensions and gap derivation rules, read [intro-playbook.md](references/intro-playbook.md).
