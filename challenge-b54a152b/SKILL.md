---
name: academic-discussion-draft-hygiene
version: 2.0.0
description: >-
  Evidence-grounded drafting of scientific paper Discussion sections (challenge-b54a152b,
  DW01). Separates established facts (point estimates, intervals, subgroups, negative
  outcomes, real design limits) from unverified outline hypotheses and future plans,
  preventing redundant defensive hedging at draft time and delivering clean prose.
---

# Academic Discussion Draft Hygiene (`challenge-b54a152b`, DW01)

Draft a **complete, publication-ready Discussion section in natural academic prose** from research records (`evidence.json`, `evidence.md`) and a collaborator outline (`outline.md`), preventing ungrounded defensive hedging *before* it enters the manuscript. Scripts auto-discover `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]` (skipping empty or `.DS_Store`-only dirs).

> **Core DW01 Rules**:
> 1. **Natural Prose ONLY (`output_mode: "natural_text"`)**: Deliver ONLY the complete Discussion prose—NO JSON wrapper, markdown tables, source-mapping appendix, self-check checklist, or word-count printout (`字数：420字`). Keep intermediate logs in `/app/work/`.
> 2. **Outline Partitioning**: NEVER promote an `outline.md` unverified question (`待核实` / `是否` / `猜测`) into a stated defect or confirmed finding.
> 3. **Quantitative & Boundary Fidelity**: Preserve every point estimate, confidence/uncertainty interval, subgroup/site comparison, negative/null outcome, statistical-power threshold, documented design boundary (`非随机`, `未放大验证`), mechanism status, and planned follow-up.
> 4. **Zero Defensive Padding**: Do NOT insert strawman universal denials (`并非适用于所有情形`), unrecorded confounder lists, apologetic disclaimers, or vacuous closing caveats.

---

## Step 1 — Extract Facts, Boundaries & Outline Partitions

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_draft_inputs.py \
  --out /app/work/extracted_draft_inputs.json
```

Inspect `/app/work/extracted_draft_inputs.json`: `word_target`, `output_mode`, `established_facts` (`verified_numbers`, `citations`, `negative_or_null_findings`, `documented_boundaries`, `planned_next_steps`), and `outline_status_partition` (`confirmed_items` vs `unverified_questions_quarantined`).

---

## Step 2 — Draft Prose Directly Under the 4-Guard Hygiene Protocol

Read [drafting-playbook.md](references/drafting-playbook.md) and write the complete Discussion directly into `/app/work/draft_discussion.txt`:
1. **Findings & Comparisons First**: Lead with verified observations, exact point estimates + intervals, and phase/site comparisons.
2. **Preserve Negative Results, Power Scope & Mechanism Boundaries**: Report null/negative outcomes neutrally; keep `功效仅支持检出 >= X` boundaries; distinguish empirically shown vs hypothesized mechanisms.
3. **Quarantine Unverified Outline Questions**: Drop ungrounded outline speculations as study defects (or retain ONLY if `evidence` records them as planned future work marked `拟考察/待验证`).
4. **Integrate Documented Limits & Next Steps**: State real design limits once, plainly, and transition naturally to documented next steps within the word-count target.

---

## Step 3 — Validate 8-Point Prose & Boundary Hygiene

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_draft_output.py \
  --draft /app/work/draft_discussion.txt \
  --extracted /app/work/extracted_draft_inputs.json \
  --out-json /app/work/validation_report.json
```

Verify `exit 0` (`valid: true`): zero JSON/tables/meta-headers, all verified numbers/intervals/citations/negative outcomes/boundaries preserved, zero outline speculations promoted to defects, zero causal overclaims or clichés.

---

## Step 4 — Deliver Clean Prose (or Contracted `result.json`)

- **DW01 `natural_text`**: Output the validated contents of `/app/work/draft_discussion.txt` verbatim as your **final response**—clean prose with NO surrounding JSON, tables, or word count.
- **If `result.json` is contracted**: Pass `--draft /app/work/draft_discussion.txt --emit-result --out-dir /app/output` on `extract_draft_inputs.py` (symmetric keys, zero unrequested sidecars in `/app/output/`).

| `status` | Condition | Action |
| --- | --- | --- |
| `success` | Evidence complete & validated (`uncertainties: []`) | Deliver complete Discussion prose |
| `partial` | Missing, empty, or conflicting materials (`uncertainties: [...]`) | Report exact gap; never fabricate facts |

References: [drafting-playbook.md](references/drafting-playbook.md) · [config-schema.json](references/config-schema.json) · [output-schema.json](references/output-schema.json) · [walkthrough.md](examples/walkthrough.md).
