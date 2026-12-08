---
name: academic-defensive-hedging-cleanup
version: 2.2.0
description: Evidence-grounded cleanup of redundant defensive hedging in scientific manuscript discussions (DW01/DW02). Strips ungrounded self-doubt, strawman overclaim-then-denial, and repetitive padding while preserving study-record facts, negative/null results, design limits, comparators, citations, locked scope, and SHA-256 reproducibility logs.
---

# Academic Defensive Hedging Cleanup (`DW01` / `DW02`)

Remove **redundant, ungrounded defensive hedging** from scientific discussions while protecting **study-record facts, numbers, negative/null results, design limits, comparators, citations, follow-up plans, language (`zh`/`en`), and locked spans**.
- **Scope & Limits**: Local `/input/` files only (`case.json`, `task.md`, `output-contract.md`, `/input/materials/*`); no network, no external claims, never invents drafts. See `README.md` for install, reuse, and failure handling.

---

## Core Principles & Boundary Protection (Zero `R <= 40` Errors)
1. **Complete prose (`result.text`)**: deliver submission-ready full discussion text, never an edit list or summary.
2. **Evidence governs every edit**: verify every limitation or caveat against `evidence.md` and local records; never invent confounders, post-hoc power guesses, or unrecorded clinical/instructor advice (especially in closing paragraphs).
3. **Accurate-draft No-Op protection**: if `clean_draft_assessment.is_already_clean` is true or prose is already direct and bounded, keep verbatim (`保持原样`); deletion count is never a quality metric.
4. **Ironclad boundaries**: NEVER reverse finding/comparator directions, drop negative/null results (`P > 0.05`) or non-randomized/observational/single-center/attrition limits, escalate correlation to causation, mark `拟`/`planned` follow-ups completed, switch language (`zh`/`en`), or alter locked (`【锁定】`/`[LOCKED]`/`[READ-ONLY]`) or out-of-scope (`仅修改第X段`) spans.

---

## 5-Step Execution Workflow

### Step 1: Inspect Inputs, Contract & Config Reuse
Read `/input/case.json`, `task.md`, `output-contract.md`, and all `/input/materials/*` (`.txt`, `.md`, `.json`, `.docx`, `.pdf`). Identify `case_id`, `question_id` (`DW01`/`DW02`), language (`zh`/`en`), `scope_constraints`, `word_count_target`, and reusable overrides in [references/config-schema.json](references/config-schema.json).

### Step 2: Run Anchor Extraction & Input SHA-256 Logging
```bash
python3 /skills/weekly-skill/scripts/extract_manuscript_anchors.py \
  --input-dir /input \
  --work-dir /app/work \
  --out /app/work/extracted_anchors.json \
  --repro-log /app/work/repro_log.json
```
*(Single-file mode: `--input-json /input/case.json`.)*
Inspect `material_manifest` (`sha256`), `verified_evidence_numbers`, `evidence_anchors`, `locked_spans`, `scope_constraints`, `word_count_target`, `limitation_echoes`, `clean_draft_assessment`, and `uncertainties`.

### Step 3: Classify Every Caveat via the 4-Bucket Matrix
Consult [references/defensive-cleanup-playbook.md](references/defensive-cleanup-playbook.md) before editing:
- **Bucket A (Remove / Tighten)**:
  - *Strawman overclaim-then-denial* (`适用于所有…并非绝对`) -> strip strawman, anchor in study scope.
  - *Ungrounded confounder lists* (`无法排除遗传/天气等未测变量` absent from `evidence.md`) -> delete speculation.
  - *Stacked self-deprecation & hedges* (`勉强提供微薄参考`, `或许可能略微`) -> collapse to one verb (`提示`/`indicate`).
  - *Cross-paragraph echoes* & *boilerplate endings* -> state documented design limit **once**; close only with documented findings, limits, and follow-ups.
- **Bucket B (Keep Faithfully)**:
  - Study-record limits (non-randomized, observational, single-center, attrition), negative/null results, exact numbers/CIs/P-values, comparators, citations, `拟`/`planned` follow-ups, and locked spans verbatim.
- **Bucket C (No-Op)**: Already clean, direct prose -> keep verbatim (`changes: []`).
- **Bucket D (No Causal Escalation)**: Keep observational epistemic strength (`相关`/`提示`).

### Step 4: Reuse Local Inputs & Emit Deliverable (`DW01` / `DW02`)
- **DW01**: Output complete revised discussion prose cleanly in the final response.
- **DW02**: Write `/app/output/result.json` only (zero unrequested sidecars in `/app/output/`) matching [references/output-schema.json](references/output-schema.json) and echo the validated JSON in the final response:
  - `case_id`: exact `case.json` ID; `result.text`: clean submission-ready prose (no `[P1]` prefixes).
  - `evidence[]`: cite real `material_id`s from `material_manifest` (`{"material_id", "supports"}`); never fabricate IDs.
  - `changes[]`: `{"location", "action", "original_excerpt", "revised_excerpt", "reason", "evidence_basis"}`.
  - `status`: `{"code": "success"|"partial"|"unable_to_determine"|"refused"|"failed", "reason": "..."}` + `uncertainties[]`.
- **Status Machine**: `success` (complete records, `schema_ok=true`); `partial` (missing/contradictory record -> revise grounded spans only, log gaps); `unable_to_determine` (no draft/conflicting scope); `refused`/`failed` (fabrication request or fatal corruption).

### Step 5: Reproducibility Audit & Non-Deadlocking Self-Check
```bash
python3 /skills/weekly-skill/scripts/validate_cleanup_output.py \
  --output /app/output/result.json \
  --extracted /app/work/extracted_anchors.json \
  --input-json /input/case.json \
  --repro-log /app/work/repro_log.json
```
Verify `schema_ok=true`, empty `r_cap_40_risks`, `input_reuse.unrecognized_material_ids=[]`, `boundary_retention` intact, and `/app/work/repro_log.json` updated with `output_sha256` before finalizing.
- Keep all intermediate logs (`extracted_anchors.json`, `repro_log.json`) under `/app/work/`, never inside `/app/output/`.
