---
name: intro-related-work-writer
version: 2.2.0
description: >-
  Source-grounded Introduction & Related Work writing skill (product-arena-04-4b82ad21,
  Writing 08). Enforces CARS 3-move Introductions (Territory -> quantitative/structural Niche
  -> scoped Occupying), axis-organized Related Work with explicit method tradeoffs (zero
  chronological/author laundry lists), bidirectional gap-to-contribution mapping, strict
  citation-key/DOI grounding, and symmetric result.json output.
---

# Introduction & Related Work Writer (`product-arena-04-4b82ad21`)

Follow this 4-step protocol across supplied `case.json`, `task.md`, `.bib`/`.ris`/`.enw`/`.json` libraries, method notes, result tables, and drafts. Write final deliverables under `/app/output` (`result.json` with exact `case_id`, all `output_contract` fields, ZERO unrequested sidecars). Never invent citations, DOIs, or metrics.

---

## Step 1 — Resilient Audit, CARS Scaffold & 5-Axis Matrix

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --out /app/work/intro_audit.json
```
Auto-discovers `[explicit, /input, /app/input, ./input, ./materials, .]`, skipping `.DS_Store`/hidden-only dirs, and parses `.bib`/`.ris`/`.enw`/`.json`/`.md`/`.tex`/`.docx`/`.pdf`. Inspect `intro_audit.json`:
- `cars_scaffold`: Territory cues (`move_1_territory`), gap-to-citation map (`move_2_niche`), verified `method_and_result_anchors[]` (`move_3_occupying`).
- `related_work_comparison_matrix[]` & `thematic_route_clusters[]`: 5 axes (`problem_setting`, `method_route`, `dataset_or_domain`, `evaluation_metric`, `limitation`; `"not_reported_in_source"` if absent).
- Draft traps: `cliches_detected_in_input_draft[]`, `laundry_list_risk_in_draft[]`, `unsupported_superlatives_in_draft[]`, `dangling_keys_in_input_draft[]`.
- Empty library -> `status="partial"` (or `"cannot_determine"` when all inputs empty); never fabricate refs.

---

## Step 2 — Enforce CARS 3-Move Intro & Axis-Organized Related Work

1. **CARS Move 1 (`research_background`)**: Open with the concrete bottleneck and technical constraints (`problem_statement`, `technical_constraints`, `why_now`). **Ban clichés** (*"近年来受到广泛关注"*, *"随着……的快速发展"*, *"In recent years... widespread attention"*, *"With the rapid development of"*).
2. **CARS Move 2 (`research_gaps[]`)**: Derive gaps from `supporting_ref_ids[]` (`shared_limitation`, `uncovered_regime`, `conflicting_findings`). Mark ungrounded hypotheses `basis_type: "author_judgment"` in `uncertainties[]`.
3. **CARS Move 3 (`contributions[]`)**: Bind each contribution 1-to-1 to a verified `method_or_result_anchor` (`Section X`, `Table Y`, `Fig. Z`, `anchor_verified_in_source: true`) and cross-link `research_gaps[].how_this_work_addresses` <-> `contributions[]`. Scope claims to tested regimes; **ban unsupported superlatives** (*"first ever"*, *"unprecedented"*, *"首次提出"*).
4. **Axis-Organized Related Work (`related_work_groups[]`)**: Group strictly by thematic comparison axis with explicit tradeoffs (`whereas`, `in contrast`, `while`)—**never** sequential *"Smith (2020) did X. Jones (2021) did Y."* or chronological lists.

---

## Step 3 — Emit Symmetric `/app/output/result.json`

Write `/app/output/result.json` (or pass `--emit-result` for scaffolded output + contracted `.md`) with symmetric keys:
- `case_id`, `status` (`"success"` on clean solvable cases; `"partial"`/`"cannot_determine"`/`"failed"` only on genuine gaps/corrupt inputs), `status_reason`, `uncertainties` (`[]` when clean).
- `result`: `draft_sections` (`introduction_text`, `related_work_text`), `cars_move_coverage`, `research_background`, `related_work_groups`, `related_work_comparison_matrix`, `research_gaps`, `contributions`, `citation_coverage_audit`.
- `evidence[]`: verbatim excerpts with `source_document_id` and `locator`.

---

## Step 4 — Run Non-Deadlocking Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_intro_output.py \
  --audit-json /app/work/intro_audit.json --out-dir /app/output --out /app/work/validation_report.json
```
- **Exit `1` (fatal)**: missing/invalid `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, placeholder stubs, or hallucinated citation keys.
- **Exit `0` (`warnings[]`)**: refine clichés, laundry lists, superlatives, missing axes/bidirectional links, unverified DOIs/numbers, or excerpt mismatches.

References: [intro-playbook.md](references/intro-playbook.md) · [cliche-and-structure-rules.json](references/cliche-and-structure-rules.json) · [output-schema.json](references/output-schema.json).
