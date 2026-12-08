---
name: evidence-driven-academic-writing
version: 2.2.0
description: >-
  Literature evidence-driven academic writing skill (challenge-b810ef56, Writing 05).
  Indexes full-text blocks, DOIs, sample sizes, [LOCKED] tokens, study designs, and
  negative/conflicting findings; enforces sentence-level claim-to-evidence grounding;
  calibrates epistemic modality; prevents cherry-picking and ungrounded superlatives;
  and delivers clean submission-ready prose to /app/output/result.json.
---

# Evidence-Driven Academic Writing (`challenge-b810ef56`)

Follow this 4-step protocol so every substantive claim binds strictly to verified passages, preserves numbers/units/`[LOCKED]` tokens verbatim, matches actual evidence strength, surfaces negative/null studies, and delivers clean prose to `/app/output/result.json` (ZERO unrequested sidecars). Scripts auto-discover `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]` (skipping empty or dotfile-only directories).

---

## Step 1 — Index Corpus, Designs, Numbers & Conflict Cues

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_evidence_corpus.py \
  --out /app/work/evidence_corpus.json \
  --md-out /app/work/evidence_corpus.md
```

Inspect `/app/work/evidence_corpus.json`:
- `sources[]`: `source_id`, `study_design`, `recommended_strength_grade` (`High`/`Moderate`/`Low`/`Very Low`), `epistemic_modality`, `finding_polarity`, `sample_sizes`, `dois`, `locked_tokens`, and numbered blocks (`source_id#P01` or `source_id#p1_b01`).
- `corpus_conflict_summary`: positive vs negative/null studies—never drop dissenting or null findings.
- `corpus_alerts[]`: `abstract_only`, `retraction_or_erratum_cue`, `preprint_unreviewed`, `unreadable_or_empty`.

---

## Step 2 — Author Evidence-Grounded Academic Prose Directly

Compose genuine academic prose in `/app/work/draft_manuscript.md` directly from the extracted corpus (never rely on template boilerplate):
1. **Sentence-Level Claim-to-Evidence Binding**: map each claim `claim_id -> supporting_record_ids[] + verbatim_excerpt + locator + epistemic_modality` using verbatim excerpts from `evidence_corpus.json`.
2. **Verbatim Number, Unit & `[LOCKED]` Fidelity**: copy numeric values, units, sample sizes, DOIs, and `[LOCKED]` tokens verbatim; forbid hallucinated citations or ungrounded superlatives (`"groundbreaking"`, `"unprecedented"`, `"irrefutable"`).
3. **Epistemic Modality Calibration**:
   - `strong_causal_consensus` (`High` — systematic review / meta-analysis / guideline): *"meta-analytic consensus indicates"*.
   - `moderate_trial` (`Moderate` — primary RCT): *"trial evidence indicates (n=...)"*; avoid *"universally established"*.
   - `correlational_tentative` (`Low` — observational cohort, preprint, abstract-only): *"observational evidence suggests"*, *"is associated with"*; **forbid** causal escalation.
   - `exploratory_preclinical` (`Very Low` — preclinical/retracted): *"preliminary preclinical data suggest"*.
4. **Balanced Synthesis**: explicitly retain negative/null studies (`support_relation: "contradicts"`) and omit meta-prefixes (`"Here is..."`) or placeholders (`TODO`/`TBD`).

---

## Step 3 — Package `/app/output/result.json`

Write `/app/output/result.json` directly (or pass `--emit-result --out-dir /app/output` on `extract_evidence_corpus.py`, or run optional JSON contract/grounding packager `/skills/weekly-skill/scripts/build_evidence_deliverable.py --corpus /app/work/evidence_corpus.json --draft /app/work/draft_manuscript.md --out-dir /app/output`).
- Clean solvable cases MUST emit `status: {"code": "success", "reason": "..."}` and `uncertainties: []`.
- Emit symmetric top-level keys (`case_id`, `deliverable`, `claim_list`, `claim_evidence_matrix`, `evidence_table`, `conflict_audit`, `preserved_facts`, `evidence_map`, `epistemic_calibration_log`, `change_log`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`).

---

## Step 4 — Verify Grounding, Key Purity & Sidecar Hygiene

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_claim_grounding.py \
  --corpus /app/work/evidence_corpus.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```

- **Exit `1` (fatal)**: missing/invalid `result.json`, wrong `case_id`, unexpected top-level keys or copied `output_contract` path keys, unrequested sidecars in `/app/output`, empty deliverable, missing `status`/`status_reason`, or placeholders.
- **Exit `0` with `warnings[]`**: review modality overclaims, omitted negative studies, `[LOCKED]`/DOI mismatches, ungrounded superlatives, or meta-prefixes before delivery.

References: [evidence-grading-playbook.md](references/evidence-grading-playbook.md) · [output-schema.json](references/output-schema.json).
