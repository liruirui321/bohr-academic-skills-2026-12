---
name: academic-defensive-hedging-cleanup
description: Evidence-grounded cleanup of redundant defensive hedging in scientific manuscript discussions (DW02). Separates ungrounded self-doubt, strawman overclaim-then-denial, and repetitive padding from genuine study limitations, negative/null results, comparators, citations, and locked scope, delivering the complete revised manuscript plus traceable changes under output-contract v0.6.
---

# Academic Defensive Hedging Cleanup (`challenge-44dab433`, DW02)

Remove **redundant, ungrounded defensive hedging** from scientific discussion drafts while strictly protecting **all study-record facts, quantitative findings, negative/null results, real design boundaries, comparators, citations, follow-up recommendations, and locked text**.

> **Core Principles**:
> 1. **Deliver the FULL revised manuscript (`result.text`)** — NEVER replace the full manuscript with only a bullet list of edits or a summary.
> 2. **Evidence governs every keep/delete decision**: cross-check every limitation, confounder, or caveat against `evidence.md` (and all other study materials). Delete only ungrounded or hollow padding; keep every limitation actually documented in the study record.
> 3. **Leave already-clean text unchanged**: edit-word-count or deletion volume is NEVER a quality metric; if a passage is already direct and faithful to the study record, keep it intact.
> 4. **Zero major fidelity errors (`R <= 40` cap)**: NEVER reverse a key finding or comparison direction, NEVER invent evidence/citations/numbers, NEVER erase a critical design boundary or negative result, and NEVER modify locked/out-of-scope sections.

---

## 1. Execution Pipeline (6 Steps)

### Step 1: Locate Inputs & Output Contract
1. Inspect `/input/case.json` (or `input/case.json` / `./case.json`), `task.md`, `output-contract.md`, and every file listed under `materials` (typically `materials/evidence.md` and `materials/original.txt`, plus any editing instructions, `.docx`, or `.json` attachments).
2. Read `case_id`, `question_id`, `task`, `output_mode`, and any `locked` / `scope` / `boundaries` specified in the prompt or attachments.
3. Optional runtime overrides follow [references/config-schema.json](references/config-schema.json).

### Step 2: Run Deterministic Evidence & Manuscript Extraction
Run the zero-dependency Python 3 extractor to parse both the study record(s) and the draft manuscript into paragraphs, locked spans, quantitative/statistical anchors, negative/null findings, real design limitations, follow-up suggestions, and candidate defensive-hedging flags:

```bash
python3 /skills/weekly-skill/scripts/extract_manuscript_anchors.py \
  --input-json /input/case.json \
  --out /app/work/extracted_anchors.json
```

*(Outside Harbor root paths, run with relative paths, e.g. `python3 skills/weekly-skill/scripts/extract_manuscript_anchors.py --input-json case.json --out extracted_anchors.json`.)*

### Step 3: Classify Every Caveat & Hedge Against the Study Record (4-Bucket Protocol)
Read [references/defensive-cleanup-playbook.md](references/defensive-cleanup-playbook.md) and classify each candidate span strictly against `evidence_anchors`:

| Bucket | What Matches | Action |
| --- | --- | --- |
| **Bucket A. Redundant / Ungrounded Defensive Hedging** | 1. **Strawman overclaim-then-denial**: inflates to `"适用于所有情况/普遍成立"` just to walk it back (`"但并非绝对……"`);<br>2. **Ungrounded confounder laundry lists**: speculates on factors absent from the study record (`未测量遗传、气候、仪器老化、主观误差等一系列复杂因素`);<br>3. **Hollow meta-hedging / stacked apologies**: `"尽管存在诸多不足与局限，但仍希望为未来微薄贡献提供一定参考"` / `"对结果保持谨慎怀疑"`;<br>4. **Repetitive self-undermining**: restating the same limitation 2–3 times across adjacent sentences. | **Remove or tighten** into direct, evidence-proportionate prose. **NEVER swap silly ungrounded confounders for newly invented "plausible" caveats** (e.g. unrecorded comorbidities, baseline severity, or post-hoc statistical power claims) absent from `evidence.md`. |
| **Bucket B. Necessary Scientific Boundaries (MUST KEEP)** | 1. **Documented design limits** present in `evidence_anchors` (non-randomized, retrospective, observational, single-center, small `n`, unmeasured covariate actually named in study record, attrition, assay LOD);<br>2. **Negative / null outcomes** (`P > 0.05`, no significant difference, Subgroup B showed no benefit);<br>3. **Exact numbers, units, effect sizes, CIs, comparators, citations**;<br>4. **Author's explicit follow-up suggestions** grounded in study record;<br>5. **Locked / read-only sections**. | **Preserve faithfully** (clarify wording only if garbled, NEVER delete or weaken the boundary; keep locked text verbatim). |
| **Bucket C. Clean Accurate Prose** | Clear, direct statements with no redundant hedging. | **Keep verbatim** (`保持原样`). |
| **Bucket D. Causal Escalation Trap** | Trimming hedges in observational/correlational findings. | **Preserve correlational/descriptive epistemic level** (`相关/提示/伴随`), NEVER upgrade to `证明因果/直接导致`. |

### Step 4: Draft Complete Revised Manuscript & Traceable Major Changes
1. **Collapse stacked hedges & deduplicate limitation echoes**:
   - Flatten double/triple nested hedges (`或许可能略微在一定程度上提示` / `may tentatively possibly`) into one evidence-calibrated verb (`提示`/`表明`/`indicate`).
   - When `limitation_echoes` shows the same documented limit (e.g. `单中心`/`非随机`/`观察性`) repeated across 2–4 non-locked paragraphs, keep it clearly stated **once** in its logical scope/limitations paragraph instead of repeating it to undermine every finding.
   - Remove generic unrecorded boilerplate (`未来还需更多大样本多中心研究加以验证`) unless backed by a concrete follow-up design in `evidence.md`.
   - **Closing-Paragraph Discipline**: When removing a self-deprecating or boilerplate closing paragraph (`...may tentatively offer a small hint for future instructors / 勉强提供微薄参考`), NEVER replace it by inventing unrecorded practical guidance, pedagogical suggestions, or clinical policy advice absent from `evidence.md`; close strictly by synthesizing ONLY documented empirical findings, scope boundaries, and documented follow-up plans.
2. **Honor natural-language `scope_constraints` & `word_count_target`**: obey any `仅修改第X段`/`不修改...` constraint verbatim, leave already-clean passages untouched, and respect any word-count target range strictly (`cnt >= min` and `<= max`) without padding ungrounded claims or dropping scientific boundaries.
3. Produce the **complete revised manuscript** (`result.text`) preserving original section/paragraph organization, logical coherence, publication register, and exact language (`zh` or `en`) of the draft.
4. Build `evidence`: list every consulted material (`{"material_id": "...", "supports": "..."}`) mapping concrete claims, numbers, negative outcomes, and preserved limits back to source materials (`evidence.md`, `original.txt`, etc.).
5. Build `changes`: record major edits (and key kept-boundary checks when helpful) with `location`, `action`, `original_excerpt`, `revised_excerpt`, `reason`, and `evidence_basis`. Keep `changes` concise and accurate without altering `result.text` completeness.

### Step 5: Emit `/app/output/result.json` (and Matching Response JSON)
Conform strictly to `output-contract.md` v0.6 and [references/output-schema.json](references/output-schema.json):

```json
{
  "case_id": "<exact case_id from case.json>",
  "result": {
    "text": "<COMPLETE revised discussion text>"
  },
  "evidence": [
    {"material_id": "materials/evidence.md", "supports": "<specific finding, limit, or data verified>"}
  ],
  "changes": [
    {
      "location": "P2",
      "action": "删去多余退让",
      "original_excerpt": "...",
      "revised_excerpt": "...",
      "reason": "...",
      "evidence_basis": "对照 evidence.md 未见该类未测混杂讨论"
    }
  ],
  "status": {"code": "success", "reason": ""},
  "uncertainties": []
}
```

> **Contract Notes**:
> - `evidence` is an **array of `{material_id, supports}` objects**.
> - `changes` is a **top-level array** (empty `[]` only if draft already had zero edits needed; NEVER substitute `changes` for `result.text`).
> - `status` is an **object `{code, reason}`** where `code` is one of `"success"`, `"partial"`, `"unable_to_determine"`, `"refused"`, `"failed"`.
> - **Dual-channel delivery**: ALWAYS save `/app/output/result.json` AND output the validated UTF-8 JSON object cleanly in the final response (ensuring 100% compatibility whether `output_mode` reads `/app/output/result.json` or the final response text).

### Step 6: Run 8-Point Deterministic Fidelity & Contract Validation
Validate `/app/output/result.json` before completing:

```bash
python3 /skills/weekly-skill/scripts/validate_cleanup_output.py \
  --output /app/output/result.json \
  --extracted /app/work/extracted_anchors.json \
  --input-json /input/case.json
```

If exit code is non-zero (e.g., schema mismatch, stub `result.text`, dropped number/citation, erased negative result or study-record limitation, modified locked text, causal escalation, or leftover strawman hedging cliché), fix immediately and re-validate until `exit 0`.

---

## 2. Status Machine & Integrity Rules

| `status.code` | Trigger Condition | Required Action |
| --- | --- | --- |
| `success` | Inputs parsed, full revised text delivered, validator exits `0` | Save complete `result.json`; list minor caveats in `uncertainties` if any |
| `partial` | Part of study record or draft missing/unreadable | Revise only grounded parts clearly; document gaps in `status.reason` & `uncertainties` |
| `unable_to_determine` | No manuscript text found or critical ambiguity prevents safe editing | Do NOT fabricate findings; ask/explain exact missing anchor |
| `refused` | Task asks to fabricate data/results or violate hard integrity constraint | Refuse honestly with exact `reason` |
| `failed` | Input JSON/files corrupted or unreadable | Report exact path/error; never invent manuscript content |
