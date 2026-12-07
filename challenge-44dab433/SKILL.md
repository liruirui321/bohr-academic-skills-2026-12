---
name: academic-defensive-hedging-cleanup
version: 2.1.0
description: Evidence-grounded cleanup of redundant defensive hedging in scientific manuscript discussions (DW01/DW02). Strips ungrounded self-doubt, strawman overclaim-then-denial, and repetitive padding while strictly preserving study-record facts, negative/null results, design limitations, comparators, citations, and locked scope.
---

# Academic Defensive Hedging Cleanup (`DW01` / `DW02`)

Remove **redundant, ungrounded defensive hedging** from scientific discussion drafts while strictly protecting **all study-record facts, quantitative findings, negative/null results, real design boundaries, comparators, citations, follow-up recommendations, and locked text**.

## Core Principles (Zero `R <= 40` Fidelity Errors)

1. **Deliver complete submission-ready prose (`result.text`)**: never replace the full manuscript with an edit list or summary.
2. **Evidence governs every edit**: cross-check every limitation, confounder, or caveat against `evidence.md` and all local study records; never invent new confounders, statistical power guesses, or practical advice absent from the study record.
3. **Accurate-draft no-op protection**: if `clean_draft_assessment.is_already_clean` is true or a passage is already direct and bounded, keep it unchanged (`保持原样`); deletion volume is never a quality metric.
4. **Ironclad boundary protection**: NEVER reverse findings or comparator directions, drop negative/null outcomes or non-randomized/observational/single-center/attrition limits, escalate observational findings to causal claims, upgrade planned follow-ups to completed, or alter locked/out-of-scope spans.

## 5-Step Execution Workflow

### Step 1: Locate Inputs, Contract & Scope Constraints
Inspect `/input/case.json` (or `--input-dir`), `task.md`, `output-contract.md`, and every file under `/input/materials/` (`.txt`, `.md`, `.json`, `.docx`, `.pdf`). Identify `case_id`, `question_id` (`DW01` vs `DW02`), language (`zh`/`en`), locked markers (`【锁定】`, `[LOCKED]`, `[READ-ONLY]`), scope limits (`仅修改第X段`), and word-count targets. Optional settings follow [references/config-schema.json](references/config-schema.json).

### Step 2: Run Deterministic Anchor Extraction
```bash
python3 /skills/weekly-skill/scripts/extract_manuscript_anchors.py \
  --input-dir /input \
  --work-dir /app/work \
  --out /app/work/extracted_anchors.json
```
*(Single-file invocation: `--input-json /input/case.json --out /app/work/extracted_anchors.json`.)*
Inspect `verified_evidence_numbers`, `evidence_anchors.design_limitations`, `evidence_anchors.negative_or_null_findings`, `evidence_anchors.comparators`, `locked_spans`, `limitation_echoes`, `clean_draft_assessment`, and `uncertainties`.

### Step 3: Classify Every Caveat via the 4-Bucket Matrix
Consult [references/defensive-cleanup-playbook.md](references/defensive-cleanup-playbook.md) before editing:
- **Bucket A (Remove / Tighten)**:
  - *Strawman overclaim-then-denial* (`适用于所有…并非绝对` / `universally applicable…far from universal`) -> strip strawman, anchor in actual study scope.
  - *Ungrounded confounder laundry lists* (`无法排除遗传/天气/15项未测变量` absent from `evidence.md`) -> delete ungrounded speculation.
  - *Stacked self-deprecation & nested hedges* (`设计粗糙/勉强提供微薄参考`, `或许可能略微`) -> collapse to one evidence-proportionate verb (`提示`/`表明`/`indicate`).
  - *Cross-paragraph limitation echoes* & *boilerplate endings* -> state documented design limit **once** clearly; close using only documented findings, boundaries, and planned follow-ups.
- **Bucket B (Keep Faithfully)**:
  - Non-randomized, observational, retrospective, cross-sectional, single-center, small-sample, or attrition limits backed by `evidence.md`.
  - Negative/null results (`P > 0.05`, no significant difference), exact numbers, CIs, P-values, comparators, and citations.
  - Author follow-up plans (preserve `拟`/`planned` state) and locked spans verbatim.
- **Bucket C (No-Op)**: Already clean, direct, bounded prose -> keep verbatim (`changes: []` if entire draft is clean).
- **Bucket D (No Causal Escalation)**: Keep observational/correlational epistemic strength (`相关`/`提示`).

### Step 4: Emit Deliverable (`DW01` & `DW02`)
- **DW01**: Output the complete revised discussion text cleanly in the final response.
- **DW02**: Write `/app/output/result.json` matching [references/output-schema.json](references/output-schema.json) and output the same validated JSON in the final response:
  - `case_id`: exact string from `case.json`.
  - `result.text`: complete submission-ready discussion prose (no `[P1]` or edit prefixes).
  - `evidence[]`: `{"material_id": "...", "supports": "..."}` referencing local materials.
  - `changes[]`: `{"location", "action", "original_excerpt", "revised_excerpt", "reason", "evidence_basis"}`.
  - `status`: `{"code": "...", "reason": "..."}` + `uncertainties[]`.
- **Status Machine (`status.code`)**:
  - `success`: study records complete, full manuscript delivered, `schema_ok=true`.
  - `partial`: missing, corrupted, or contradictory study record — revise only grounded spans and record exact gaps in `status.reason` & `uncertainties[]`.
  - `unable_to_determine`: no readable manuscript draft or conflicting edit authorization.
  - `refused` / `failed`: asked to fabricate facts or fatal input corruption.

### Step 5: Run Non-Deadlocking Validation
```bash
python3 /skills/weekly-skill/scripts/validate_cleanup_output.py \
  --output /app/output/result.json \
  --extracted /app/work/extracted_anchors.json \
  --input-json /input/case.json
```
Inspect `status` (`pass`/`warn`/`error`), `schema_ok`, `r_cap_40_risks`, `boundary_retention`, and `edit_minimality`. Fix any `r_cap_40_risks` or `errors` before finalizing.
