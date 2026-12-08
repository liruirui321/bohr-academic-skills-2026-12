---
name: evidence-driven-academic-writing
version: 2.1.0
description: >-
  Literature evidence-driven academic writing skill (challenge-b810ef56, Writing 05).
  Indexes full-text blocks, DOIs, sample sizes, study designs, and negative/conflicting
  findings; enforces strict claim-to-evidence binding (claim_id -> supporting_record_ids
  + verbatim_excerpt + locator); calibrates epistemic modality (strong causal/consensus
  only for RCT/meta-analysis consensus; correlational/tentative for observational/preprint);
  prevents cherry-picking; and emits submission-ready prose to /app/output/result.json.
---

# Evidence-Driven Academic Writing (`challenge-b810ef56`)

Follow this 4-step protocol so every substantive claim binds strictly to verified `/input` passages, matches actual evidence strength, balances conflicting findings, and delivers clean submission-ready prose to `/app/output/result.json` (ZERO unrequested sidecars).

---

## Step 1 — Index Corpus, Designs & Conflict Cues

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_evidence_corpus.py \
  --input-dir /input \
  --out /app/work/evidence_corpus.json \
  --md-out /app/work/evidence_corpus.md
```

Inspect `/app/work/evidence_corpus.json`:
- `sources[]`: `source_id`, `study_design`, `recommended_strength_grade` (`High`/`Moderate`/`Low`/`Very Low`), `epistemic_modality` (`strong_causal_consensus`/`moderate_trial`/`correlational_tentative`/`exploratory_preclinical`), `finding_polarity`, `sample_sizes`, `dois`, and numbered blocks (`source_id#P01` or `source_id#p1_b01`).
- `corpus_conflict_summary`: positive vs negative/null studies so dissenting evidence is never omitted.
- `corpus_alerts[]`: `abstract_only`, `retraction_or_erratum_cue`, `preprint_unreviewed`, or `unreadable_or_empty`.

---

## Step 2 — Bind Claims & Calibrate Epistemic Modality

Write `/app/work/draft_manuscript.md` (and optionally `/app/work/evidence_bundle.json`):
1. **Claim-to-Evidence Binding Matrix**: map every claim `claim_id -> supporting_record_ids[] + verbatim_excerpt + locator + epistemic_modality`. Copy `verbatim_excerpt` verbatim from `evidence_corpus.json` blocks.
2. **Epistemic Modality Calibration (Zero Causal Escalation)**:
   - `strong_causal_consensus` (`High` — systematic review / meta-analysis / guideline consensus): *"meta-analytic consensus indicates"*.
   - `moderate_trial` (`Moderate` — single primary RCT): *"trial evidence indicates (n=...)"*; avoid *"universally established"*.
   - `correlational_tentative` (`Low` — observational cohort, preprint, abstract-only): *"observational evidence suggests"*, *"is associated with"*; **forbid** *"proves causation"*, *"causes"*, *"必然导致"*, *"已被充分证实"*.
   - `exploratory_preclinical` (`Very Low` — in-vitro/animal/retracted): *"preliminary preclinical data suggest"*; never extrapolate to clinical efficacy.
3. **Balanced Synthesis**: explicitly surface conflicting/null findings (`support_relation: "contradicts"`) with sample sizes and conditions—forbid one-sided cherry-picking. Write clean submission-ready prose without meta-prefixes (`"Here is..."`, `"Abstract-only report... indicates:"`) or placeholders.

---

## Step 3 — Build `/app/output/result.json`

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_evidence_deliverable.py \
  --corpus /app/work/evidence_corpus.json \
  --draft /app/work/draft_manuscript.md \
  --out-dir /app/output
```

Verify `/app/output/result.json` emits a 100% symmetric top-level schema across Clean & Trap cases (`case_id`, `deliverable`, `claim_list`, `claim_evidence_matrix`, `evidence_table`, `conflict_audit`, `preserved_facts`, `evidence_map`, `epistemic_calibration_log`, `change_log`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`).

---

## Step 4 — Verify Grounding Without Deadlocks

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_claim_grounding.py \
  --case-json /input/case.json \
  --corpus /app/work/evidence_corpus.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```

- **Exit `1` (fatal)**: invalid/missing `result.json`, wrong `case_id`, empty deliverable, missing `status` or `status_reason`, missing required `output_contract` file, or placeholder stubs (`TODO`/`TBD`/`FIXME`). Fix immediately.
- **Exit `0` with `warnings[]`**: review warnings (modality overclaim, cherry-picking omission, missing binding matrix, DOI/excerpt mismatch, meta-prefix prose) and refine before delivery.

References: [evidence-grading-playbook.md](references/evidence-grading-playbook.md) · [output-schema.json](references/output-schema.json).
