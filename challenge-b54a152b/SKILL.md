---
name: academic-discussion-draft-hygiene
description: Evidence-grounded drafting of scientific paper Discussion sections (DW01, natural_text output). Separates established facts (point estimates, intervals, subgroups, negative outcomes, real design limits) from unverified outline hypotheses and future plans, preventing redundant defensive hedging at draft time and delivering clean, publication-ready prose with no JSON or meta-tables.
---

# Academic Discussion Draft Hygiene (`challenge-b54a152b`, DW01)

Draft a **complete, publication-ready Discussion section directly in natural academic prose** from research records (`evidence.json`, `evidence.md`) and a collaborator outline (`outline.md`), preventing redundant, ungrounded defensive hedging *before* it enters the manuscript.

> **Critical DW01 Delivery & Fidelity Rules**:
> 1. **Natural Prose ONLY (`output_mode: "natural_text"`)**: The final response MUST contain **ONLY the complete Discussion prose** — NO JSON wrapper, NO markdown tables, NO source-mapping appendix, NO self-evaluation checklist, NO word-count printout (`字数：420字`). Keep all intermediate verification artifacts in `/app/work/`.
> 2. **Outline Source Partitioning**: NEVER convert an `outline.md` unverified question/speculation (`待核实问题` / `是否还存在……` / `猜测`) into a stated defect or confirmed finding of the study.
> 3. **Quantitative & Boundary Precision**: Preserve every point estimate, confidence/uncertainty interval (`点估计与区间`), subgroup/two-phase/two-plant comparison, negative/null finding, statistical-power effect threshold (`功效针对的效应范围`), real design boundary (e.g., `非随机设计`, `未开展放大验证`), mechanism status (confirmed vs. hypothesized), and planned follow-up without escalation or omission.
> 4. **Zero Redundant Defensive Padding**: Do NOT insert strawman universal-applicability denials (`并非适用于所有情形`), unrecorded confounder laundry lists, repetitive apologetic disclaimers, or vacuous closing caveats absent from `evidence.json`/`evidence.md`.

---

## 1. Execution Pipeline (6 Steps)

### Step 1: Load Case Contract & All Input Materials
1. Inspect `/input/case.json` (or `input.json`), `task.md`, `common/task-instruction.txt`, `common/output-requirements.md`, and every file under `materials/` (`evidence.json`, `evidence.md`, `outline.md`, plus any extra attachments).
2. Extract:
   - Word-count target (e.g., `350–500字` or `500–700字`) and language (`zh`/`en`).
   - Delivery mode (`output_mode == "natural_text"` -> final response is pure prose; do NOT wrap in JSON).
   - Required topical comparisons and boundaries specified in `task`.
3. Optional runtime settings follow [references/config-schema.json](references/config-schema.json).

### Step 2: Run Deterministic Evidence & Outline Partitioning
Run the zero-dependency Python 3 extractor to parse `evidence.json`, `evidence.md`, and `outline.md` into `/app/work/extracted_draft_inputs.json`:

```bash
python3 /skills/weekly-skill/scripts/extract_draft_inputs.py \
  --input-json /input/input.json \
  --out /app/work/extracted_draft_inputs.json
```

*(Outside Harbor paths, use relative paths and whichever of `case.json`/`input.json` exists.)*

**What the script separates:**
- `established_facts`: verified numeric metrics (point estimates, intervals/CIs, sample sizes, `P` values), phase/site comparators, negative/null outcomes, power-effect boundaries, scale-up verification status, and confirmed vs. unverified mechanisms.
- `documented_limitations`: ONLY real design limits recorded in `evidence.json`/`evidence.md` (e.g., non-randomized assignment, small sample, unverified scale-up).
- `outline_status_partition`: flags which items in `outline.md` are **unverified questions/speculations** (must NOT be written as real study flaws or confirmed findings) vs. **confirmed outline structure** vs. **author follow-up plans**.

### Step 3: Draft Using the 4-Guard Hygiene Protocol
Read [references/drafting-playbook.md](references/drafting-playbook.md) and draft the complete Discussion directly into `/app/work/draft_discussion.txt`:
1. **Findings & Comparisons First**: Lead cleanly with concrete empirical observations, exact point estimates + intervals, and structured comparisons (product concentration vs. biomass, Stage 1 vs. Stage 2, Plant A vs. Plant B vs. independent validation).
2. **Preserve Negative Results, Power Scope & Mechanism Boundaries**:
   - Report null/negative outcomes neutrally and directly without apologizing for them.
   - When `evidence` states what effect size a study was powered to detect (`功效仅支持检出 >= X 的效应`), preserve both the threshold and the boundary cleanly.
   - Distinguish **empirically demonstrated mechanisms** from **proposed/hypothesized mechanisms**.
3. **Quarantine Unverified Outline Questions**:
   - If `outline.md` asks `"会不会受环境温度波动影响（待核实）"` or speculates about unrecorded factors NOT present in `evidence`, **drop it as a defect** (or mention ONLY if `evidence` explicitly marks it as an author-intended future test, keeping strict `待验证/拟考察` status). NEVER state it as an established limitation or source of bias.
4. **Integrate Real Design Boundaries & Next Steps Proportionately**:
   - State documented limits (`非随机设计`、`尚未进行放大验证`) once, plainly, in proportion to the data, and connect naturally to the author's recorded next step (`拟开展……`) within the target word count.

### Step 4: Self-Audit Draft Against Extracted Anchors (`/app/work/draft_discussion.txt`)
Run the 8-point deterministic prose validator before finalizing output:

```bash
python3 /skills/weekly-skill/scripts/validate_draft_output.py \
  --draft /app/work/draft_discussion.txt \
  --extracted /app/work/extracted_draft_inputs.json \
  --input-json /input/input.json
```

Verify `exit 0`:
- Zero JSON/markdown fences, zero tables, zero meta-headers/word-count notes.
- All verified point estimates, intervals, citations, negative findings, and real limitations preserved.
- Zero unverified outline speculations promoted to defects.
- Zero redundant defensive clichés or observational causal escalations.
- Word count stays cleanly within or close to target range.

### Step 5: Deliver Final Main Response (Clean Prose Only)
- Output the validated contents of `/app/work/draft_discussion.txt` verbatim as your **final response text** — clean, publication-ready prose with NO surrounding explanation, JSON, tables, or word count.
- Do NOT write extraneous JSON wrappers into the main response (conform to `common/output-requirements.md` v0.10 `# 自然正文交付`).
- If input materials are genuinely missing or corrupted, honestly explain the exact gap instead of fabricating facts (`unable_to_determine` / `failed` notice only when blocking).

---

## 2. Status Handling (On Missing or Conflicting Inputs Only)
- **Complete inputs**: Deliver ONLY the clean Discussion prose; keep all audit metadata inside `/app/work/`.
- **Missing/corrupted evidence or draft conflict**: Honestly state the missing/conflicting file or data gap clearly so the user knows what could not be verified; never invent numbers, intervals, or references.
