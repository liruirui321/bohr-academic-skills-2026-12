---
name: evidence-driven-academic-writing
version: 2.0.0
description: >-
  Literature evidence-driven academic writing skill (challenge-b810ef56, Writing 05).
  Auto-discovers sources, indexes full-text verbatim blocks, DOIs, sample sizes, and
  study designs in 1 fast call; calibrates epistemic hedges against evidence strength;
  prevents observational overclaiming and conflict suppression; and delivers the 3-stage
  Claim List -> Evidence Table -> Calibrated Manuscript to /app/output/result.json
  honoring all live output_contract fields.
---

# Evidence-Driven Academic Writing (`challenge-b810ef56`, V2)
# 文献证据驱动写作：找得到 · 对得上 · 说得准 · 复得现

Follow this **4-step protocol** so every substantive claim is traceable to an exact source passage, calibrated to actual study design and strength, and delivered cleanly to `/app/output/result.json` (or `./output/result.json` locally) without retry loops.

---

## Step 1 — Index Literature Corpus, Study Designs & Hedge Rules (一键建立证据索引)

Run the fast (`< 1s`) source indexer (auto-discovers `/input`, `/app/input`, `./input`, or `.`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_evidence_corpus.py \
  --out /app/work/evidence_corpus.json \
  --md-out /app/work/evidence_corpus.md
```
*(In a local non-`/app` workspace, use relative paths `skills/weekly-skill/scripts/...`, `--out work/evidence_corpus.json`, `--md-out work/evidence_corpus.md`.)*

Inspect `evidence_corpus.json` for:
1. **`sources[]`**: every file/record with `source_id`, `study_design`, `recommended_strength_grade` (`High`/`Moderate`/`Low`/`Very Low`), `epistemic_hedge_guide`, `sample_sizes`, `dois`, and numbered blocks (`source_id#P01` or `source_id#p1_b01`).
2. **`corpus_alerts[]`**: `abstract_only`, `retraction_or_erratum_cue`, `preprint_unreviewed`, or `unreadable_or_empty`.

---

## Step 2 — Draft Calibrated Prose & 3-Stage Evidence Mapping (校准措辞 · 绑定依据)

Write `/app/work/draft_manuscript.md` (and optionally `/app/work/evidence_bundle.json` with `claim_list`, `evidence_table`, `change_log`, `uncertainties`):

1. **Epistemic Calibration Rules (证据强度与措辞一一对应)**:
   - **`High` (`systematic_review`, `guideline`)**: *"consistent evidence indicates"*, *"多项系统综述一致表明"*.
   - **`Moderate` (`primary_rct`)**: *"trial evidence indicates (n=...)"*, *"随机对照试验提示"*; avoid *"universally established"*.
   - **`Low` (`observational_cohort`, `preprint`, `abstract_only`)**: *"observational evidence suggests"*, *"associated with"*, *"观察性队列提示"*; **forbid** *"definitively proves causation"*, *"必然导致"*, *"已被充分证实"*, *"学界公认"*.
   - **`Very Low` (`in_vitro_preclinical`)**: *"preliminary preclinical data suggest"*, *"体外/动物实验提示"*; never extrapolate directly to clinical efficacy.
2. **Conflict & Boundary Honesty (冲突与边界透明披露)**:
   - Never hide dissenting/null studies (`support_relation: "contradicts"`); state both directions with sample sizes and conditions.
   - Disclose `abstract_only`, `preprint`, secondary citations (`secondary_citation: true`), and retractions in both prose and `uncertainties[]`.
   - Copy `verbatim_excerpt` directly from `evidence_corpus.json` blocks—never paraphrase inside `verbatim_excerpt`.

---

## Step 3 — Build `/app/output/result.json` & Editable Deliverable (生成契约交付物)

Run the 1-call builder and epistemic hedge calibrator (`build_evidence_deliverable.py`), which reads `draft_manuscript.md` (and auto-constructs `claim_list` / `evidence_table` / `evidence_map` if `--bundle` is omitted, plus dynamically honors all `output_contract` fields from `case.json`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_evidence_deliverable.py \
  --corpus /app/work/evidence_corpus.json \
  --draft /app/work/draft_manuscript.md \
  --out-dir /app/output
```
*(Pass `--bundle /app/work/evidence_bundle.json` if you authored explicit `claim_list` and `evidence_table` JSON.)*

### Mandatory `/app/output/result.json` Requirements
1. **Always deliver `/app/output/result.json`** (plus `/app/output/evidence_report.md` or any path specified by `output_contract`).
2. Preserve exact **`case_id`** and **every field required by live `case.json["output_contract"]`** (including `deliverable`, `preserved_facts`, `evidence_map`, `change_log`, `result`, `evidence`, `status`, `status_reason`, `uncertainties`).
3. Keep numbers, units, and DOIs strictly grounded in `evidence_corpus.json`.

---

## Step 4 — Verify Claim Grounding Without Deadlocks (复核交付)

Run the zero-deadlock validator:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_claim_grounding.py \
  --corpus /app/work/evidence_corpus.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```

- **Exit `1` (blocking)**: missing/invalid `result.json`, wrong `case_id`, empty `deliverable`, missing required `output_contract` file, or placeholder stubs (`TODO`/`TBD`/`FIXME`/`lorem ipsum`). Fix immediately.
- **Exit `0` with `warnings[]`**: inspect any epistemic overclaim, DOI, excerpt, conflict, or abstract-only warning and refine prose/uncertainties if within budget.

---

## Reference Map & Status Machine

| `status.code` | Condition (适用条件) | Required Action (处理动作) |
| --- | --- | --- |
| `success` | All claims grounded in full texts, calibrated wording, 0 major corpus alerts | Emit `/app/output/result.json` + editable `.md` |
| `partial` | Any `abstract_only`, missing full text, preprint, conflict, or secondary citation | Deliver grounded claims cleanly; list exact gaps in `uncertainties[]` |
| `unable_to_determine` | No usable literature or unreadable sources | Do NOT invent evidence; list missing materials honestly |

- [references/evidence-grading-playbook.md](references/evidence-grading-playbook.md): study design hierarchy, hedge lexicon, and conflict rules.
- [references/output-schema.json](references/output-schema.json): full 3-stage `result.json` schema.
- **Flexible workspace discovery**: scripts automatically check `--input-dir`, `--case-json` parent, `/input`, `/app/input`, `./input`, and `./materials` without scanning unrelated directories, and default outputs to `/app/output` (or `./output` locally).
- **1-call traceability chain**: every delivered claim binds `claim -> verbatim_excerpt -> study_design -> strength_grade -> calibrated_wording` so reviewers can verify provenance in seconds.
- **Local run shorthand**: when invoked from a local sandbox with `skills/weekly-skill/`, replace `/skills/weekly-skill/` with `skills/weekly-skill/` and `/app/work` with `work`.
