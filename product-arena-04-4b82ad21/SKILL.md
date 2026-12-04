---
name: intro-related-work-writer
version: 2.0.0
description: >-
  Source-grounded Introduction & Related Work writing skill (product-arena-04-4b82ad21,
  Writing 08). Auto-discovers supplied literature, method notes, and figure/table anchors;
  builds a 5-dimension Related-Work Comparison Matrix (problem_setting, method_route,
  dataset, metric, limitation) and Gap-to-Contribution Traceability map; bans empty
  cliché openers and chronological paper lists; preserves all citations and numbers;
  and delivers /app/output/result.json honoring live output_contract fields.
---

# Introduction & Related Work Writer (`product-arena-04-4b82ad21`, V2)
# 引言与相关工作写作：立得住 · 分得清 · 说得实 · 对得上

Follow this **4-step protocol** for any Introduction or Related Work drafting/revision task. Scripts auto-discover `/input`, `/app/input`, `./input`, or `.` and default outputs to `/app/output` (or `./output` locally). Never fabricate citations, metrics, or unverified experimental scope.

---

## Step 1 — Audit Materials & Build Comparison Matrix (建立对比矩阵与锚点索引)

Run the fast (`< 2s`) matrix & traceability builder:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --out /app/work/intro_audit.json \
  --emit-result \
  --out-dir /app/output
```
*(In a local non-`/app` workspace, use relative paths `skills/weekly-skill/scripts/...`, `--out work/intro_audit.json`, and `--out-dir output`. You can also pass `--skeleton-out /app/work` or `--draft /app/work/intro_draft.json`.)*

Inspect `/app/work/intro_audit.json` for:
1. **`related_work_comparison_matrix[]`**: every supplied paper extracted across 5 forced dimensions: `problem_setting`, `method_route`, `dataset`, `metric`, and `limitation` (`"not_reported_in_source"` where absent).
2. **`thematic_route_clusters[]`**: references grouped by technical route rather than publication year.
3. **`gap_to_contribution_traceability[]`** & **`method_and_result_anchors[]`**: exact `Section X`, `Table Y`, `Fig. Z`, and `corpus_numbers[]` available for contribution binding.
4. **`cliches_detected_in_input_draft[]`** & **`chronological_listing_risk[]`**: existing filler openers and year-by-year listing patterns to eliminate.
5. **`library_empty`**: if `true` or full texts are missing, log honestly in `uncertainties[]`—never invent references from memory.

---

## Step 2 — Draft Grounded Background & Thematic Related Work (立得住 · 分得清)

Using `intro_audit.json` (and starting from `intro_skeleton.json` if helpful), write substantive, source-bound prose:

1. **`research_background` (立得住)**:
   - Open directly with the concrete scientific bottleneck, technical constraints, and why existing capability hits a ceiling now (`problem_statement`, `technical_constraints`, `why_now`).
   - **Strictly forbidden cliché openers**: *"近年来受到广泛关注"*, *"随着……的快速发展"*, *"In recent years, ... has attracted widespread attention"*, *"With the rapid development of..."*, *"plays an increasingly important role in"*.
2. **`related_work_groups[]` (分得清)**:
   - Organize prose and structured groups thematically by `problem_setting`, `method_route`, `dataset`, `metric`, or `limitation`.
   - Ensure every group reports all 5 matrix dimensions (`problem_setting`, `method_route`, `dataset`, `metric`, `limitation`) plus `tradeoffs_and_limitations`.
   - **Strictly forbidden chronological lists**: never write one-paper-per-sentence year-ordered summaries (*"In 2019, A... In 2020, B... In 2021, C..."*). Contrast assumptions, datasets, metrics, and tradeoffs within each route.
   - Example comparison phrasing: *"While lexical matchers (ref_a) achieve fast candidate retrieval on DBP15K, they degrade under alias drift; conversely, homophily GNNs (ref_b) capture structural neighborhoods on DWY100K but assume degree symmetry."*

---

## Step 3 — Trace Gaps to Verified Contributions & Emit `/app/output/result.json` (说得实 · 对得上)

1. **`research_gaps[]` (说得实)**:
   - Derive every gap from cited `supporting_ref_ids[]` (`shared_limitation`, `uncovered_regime`, or `conflicting_findings`) and state `how_this_work_addresses`.
   - If a gap is an unverified hypothesis, explicitly set `basis_type: "author_judgment"` and log it in `uncertainties[]`.
2. **`contributions[]` (对得上)**:
   - Bind every contribution 1-to-1 to a real `method_or_result_anchor` (`Section 3.1`, `Table 2`, `Fig. 3`) with `anchor_verified_in_source: true/false`.
   - **Citation & Number Preservation**: preserve exact citation keys from `supplied_references` and exact metrics/units from `corpus_numbers[]`—never exaggerate beyond tested datasets or conditions.

### Mandatory `/app/output/result.json` & Contract Rules
Emit `/app/output/result.json` and `/app/output/intro_and_related_work.md` directly (pass `--draft /app/work/intro_draft.json` if you authored custom prose):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --out /app/work/intro_audit.json \
  --emit-result \
  --out-dir /app/output
```
Verify `/app/output/result.json` contains:
- Exact **`case_id`** and **every field required by live `case.json["output_contract"]`** (including `deliverable`, `preserved_facts`, `evidence_map`, `change_log` when contracted).
- `status`, `status_reason`, `result` (`draft_sections`, `research_background`, `related_work_groups`, `related_work_comparison_matrix`, `research_gaps`, `contributions`, `citation_coverage_audit`), `evidence[]` (verbatim excerpts grounded in input), and `uncertainties[]`.

---

## Step 4 — Verify Deliverables Without Deadlocks (复核交付)

Run the zero-deadlock validator:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_intro_output.py \
  --audit-json /app/work/intro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

- **Exit `1` (blocking)**: missing/invalid `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, or placeholder stubs (`TODO`/`TBD`/`FIXME`/`lorem ipsum`). Fix immediately.
- **Exit `0` with `warnings[]`**: check warnings for residual clichés, chronological year patterns, missing matrix fields, unverified anchors, or numeric/citation drift and refine if within budget.

---

## Reference Map & Anti-Cliché / Fallback Rules

| Failure Mode (常见失分点) | V2 Guardrail (V2 纠偏机制) |
| --- | --- |
| Cliché opener ("近年来受到广泛关注") | Replace with concrete bottleneck + failure mode of prior regime |
| Chronological list ("In 2019... In 2020...") | Group by `method_route` / `problem_setting` and compare all 5 matrix dimensions |
| Ungrounded novelty claim | Require `supporting_ref_ids[]` for gaps and `method_or_result_anchor` for contributions |
| Citation or numeric drift | Cross-check every citation key against `supplied_references` and every metric against `corpus_numbers[]` |
| Empty or abstract-only library | Set `status: "partial"` or `"cannot_determine"`, log exact gap in `uncertainties[]`, never fabricate refs |

- [references/intro-playbook.md](references/intro-playbook.md): 4-pillar writing rubric & gap derivation rules.
- [references/cliche-and-structure-rules.json](references/cliche-and-structure-rules.json): banned cliché regexes & comparison dimensions.
- [references/output-schema.json](references/output-schema.json): full `result.json` schema.
- **Flexible input handling**: if `references` are in `.bib`, `.pdf`, or inline `case.json`, `audit_intro_materials.py` auto-discovers and merges all sources into one unified comparison matrix.
- **Bilingual alignment**: match the language requested in `task.md` / `case.json` (Simplified Chinese or English), keeping technical terms and proper nouns consistent with the source materials.
