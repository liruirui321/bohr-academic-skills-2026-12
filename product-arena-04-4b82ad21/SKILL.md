---
name: intro-related-work-writer
version: 2.1.0
description: >-
  Source-grounded Introduction & Related Work writing skill (product-arena-04-4b82ad21,
  Writing 08). Enforces CARS 3-move structure (Territory, Niche, Occupying), thematic
  multi-axis related-work synthesis (never chronological or author-by-author laundry lists),
  strict gap-to-citation traceability, ban on cliché openers and unsupported novelty
  superlatives, and 1-to-1 contribution alignment to verified source anchors.
---

# Introduction & Related Work Writer (`product-arena-04-4b82ad21`)

Follow this 4-step protocol for `/input/case.json`, `/input/task.md`, supplied literature/BibTeX libraries, method notes, result tables, and existing drafts. Work under `/app/work` and write final deliverables under `/app/output` (`result.json` with exact `case_id` and all `output_contract` fields; ZERO unrequested sidecars). Never invent citations, metrics, or experimental scope.

---

## Step 1 — Audit Materials, Matrix & Draft Traps

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --input-dir /input \
  --out /app/work/intro_audit.json
```

Inspect `/app/work/intro_audit.json` for:
- `cars_scaffold`: Territory cues (`move_1_territory`), gap-to-citation map (`move_2_niche`), and verified `method_and_result_anchors[]` (`move_3_occupying`).
- `related_work_comparison_matrix[]` & `thematic_route_clusters[]`: supplied refs organized across 5 axes (`problem_setting`, `method_route`, `dataset_or_domain`, `evaluation_metric`, `limitation`; `"not_reported_in_source"` where absent).
- `cliches_detected_in_input_draft[]`, `laundry_list_risk_in_draft[]`, `unsupported_superlatives_in_draft[]`, `dangling_keys_in_input_draft[]`.
- `library_empty` / `unreadable_files`: if empty or unreadable, log in `uncertainties[]` and set `status="partial"` or `"cannot_determine"`—never invent refs.

---

## Step 2 — Enforce CARS 3-Move Intro & Multi-Axis Related Work

1. **CARS Move 1 — Establishing Territory (`research_background`)**:
   - Open directly with the concrete scientific bottleneck, technical constraints, and why existing capability hits a ceiling now (`problem_statement`, `technical_constraints`, `why_now`).
   - **Ban clichés**: *"近年来受到广泛关注"*, *"随着……的快速发展"*, *"In recent years... attracted widespread attention"*, *"With the rapid development of"*.
2. **CARS Move 2 — Establishing a Niche (`research_gaps[]`)**:
   - Derive every gap directly from cited `supporting_ref_ids[]` (`shared_limitation`, `uncovered_regime`, `conflicting_findings`). Mark unverified hypotheses `basis_type: "author_judgment"` and log in `uncertainties[]`.
3. **CARS Move 3 — Occupying the Niche (`contributions[]`)**:
   - Bind each contribution 1-to-1 to a verified `method_or_result_anchor` (`Section X`, `Table Y`, `Fig. Z`, `anchor_verified_in_source: true/false`).
   - **Ban unsupported novelty superlatives** (*"first ever"*, *"unprecedented"*, *"首次提出"*, *"前所未有"*) unless explicitly verified across `/input`.
4. **Thematic Multi-Axis Related Work (`related_work_groups[]`)**:
   - Group literature by methodological/application axis (`method_route`, `problem_setting`, `dataset_or_domain`, `evaluation_metric`, `limitation`) with explicit comparative `tradeoffs_and_limitations`.
   - **Never** write sequential *"Author A did X; Author B did Y"* or year-by-year laundry lists.

---

## Step 3 — Assemble `/app/output/result.json`

Write `/app/output/result.json` (plus any file explicitly required by `output_contract`):
- `case_id` and all `output_contract` fields; `status: "success"` on clean solvable cases (`"partial"`/`"cannot_determine"` only when sources are missing/unreadable or anchors cannot be verified), `status_reason`, `uncertainties[]`.
- `result`: `draft_sections` (`introduction_text`, `related_work_text`), `cars_move_coverage`, `research_background`, `related_work_groups`, `related_work_comparison_matrix`, `research_gaps`, `contributions`, `citation_coverage_audit`.
- `evidence[]`: verbatim excerpts grounded in `/input` with `source_document_id` and `locator`.

---

## Step 4 — Run Non-Deadlocking Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_intro_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/intro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

- **Exit `1` (fatal)**: invalid/missing `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, placeholder stubs (`TODO`/`TBD`/`FIXME`), or hallucinated citation keys not in `supplied_references`. Fix immediately.
- **Exit `0` with `warnings[]`**: review warnings (clichés, laundry-list pattern, unsupported superlatives, missing matrix axes, unverified anchors, or excerpt/numeric mismatch) and refine prose cleanly.

References: [intro-playbook.md](references/intro-playbook.md) · [cliche-and-structure-rules.json](references/cliche-and-structure-rules.json) · [output-schema.json](references/output-schema.json).
