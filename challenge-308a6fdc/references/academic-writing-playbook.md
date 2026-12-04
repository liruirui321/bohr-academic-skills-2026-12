# Academic Writing Playbook (`challenge-308a6fdc`, Writing 01)

## 1. Four Core Quality Axes & Failure Prevention

| Axis | Common Baseline-Agent Failure | Deterministic Guardrail in This Skill |
| --- | --- | --- |
| **写得实 (Fact Grounding)** | Invents plausible `n`, `P` values, temperatures, or missing table rows; silently resolves contradictory numbers across notes. | `fact_registry` indexes every number+unit from materials; `validate_writing_output.py` blocks unverified numbers and enforces flagging cross-file conflicts. |
| **引得对 (Citation & DOI Fidelity)** | Attaches decorative citations `[1,2,3]` to unrelated sentences, fabricates DOIs, or alters author/year metadata. | `bib_entries` extracts actual author/year/DOI/title; validator checks every inline citation & DOI against `material_index.json`. |
| **全得起来 (Structural Completeness)** | Drops Ethics/Data Availability/Competing Interests or delivers an outline/bulleted advice instead of full prose. | Checks section & declaration checklist; writes complete editable prose and explicitly logs absent source fields in `missing_sections_or_fields` + `uncertainties`. |
| **改得动 (Editable & Traceable)** | Strips heading numbers, breaks `Fig. N`/`Table N` numbering, or omits `evidence_map`/`change_log`. | Preserves Markdown/LaTeX headings, figure/table labels, and locked spans; builds machine-readable `preserved_facts`, `evidence_map`, and `change_log`. |

---

## 2. Cross-Material Conflict & Missing-Data Protocol

1. **Numeric / Sample-Size Conflict** (e.g., Lab notes state `n = 48` while summary CSV has `45` rows):
   - NEVER pick one silently.
   - Report the discrepancy explicitly in `uncertainties` and `change_log` (`requires_human_review: true`), and downgrade `status.code` to `"partial"` if the discrepancy affects a primary outcome.
2. **Missing Section Material** (e.g., Ethics approval ID or funding grant number absent from input):
   - Write `[待补充：伦理审批编号，原始材料未提供]` or `[MISSING: Ethics approval ID not in source materials]` ONLY inside a declared placeholder if the template requires a section slot, OR omit from prose and list it in `missing_sections_or_fields` + `uncertainties`—NEVER invent an approval number like `IRB-2025-001`.
3. **Observational vs. Causal Boundary**:
   - If materials describe cohort, cross-sectional, correlational, or retrospective records, use associative verbs (`associated with`, `correlated with`, `提示……相关`) rather than causal assertions (`causes`, `proves causation`, `直接导致`).

---

## 3. Anti-AI-Tell & Publication Register Rules

- Eliminate meta-narration (`"本文将围绕……展开"`, `"以下是为您撰写的论文"`).
- Eliminate symmetric filler (`"不仅……而且……"`, `"不是……而是……"` when used repetitively) and hollow uplift closings (`"为该领域的发展奠定了坚实的基础"`).
- Keep concrete methods, exact reagents/parameters/models, exact statistics, and bounded interpretations.
