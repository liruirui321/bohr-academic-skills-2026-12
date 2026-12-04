---
name: evidence-driven-academic-writing
version: 1.0.0
description: >-
  Literature evidence-driven academic writing skill (challenge-b810ef56, Writing 05).
  Decomposes writing tasks into atomic claims, extracts full-text verbatim evidence with
  page/block locators, grades evidence strength by study design and sample size, enforces
  epistemic calibration and conflict disclosure, and delivers the 3-stage Claim List ->
  Evidence Table -> Calibrated Manuscript pipeline under output-contract.
---

# Evidence-Driven Academic Writing (`challenge-b810ef56`, Writing 05)

Ensure every substantive claim in academic prose is **traceable to a verified passage**, **calibrated to true evidence strength**, and **transparent about conflicts, abstract-only limits, and uncertainty**.

> **Four Core Guarantees**:
> 1. **找得到 (Findable)**: Break prose into atomic claims (`C01`, `C02`, ...) and link each claim to exact source blocks/pages—preferring full text over abstracts.
> 2. **对得上 (Matched)**: Verify bibliographic metadata (authors, year, journal, DOI), study type (`RCT` vs `observational` vs `in vitro` vs `preprint` vs `review`), and verbatim passage support (`supports` / `partial` / `contradicts` / `indirect`).
> 3. **说得准 (Calibrated)**: Match prose certainty strictly to evidence strength (`High` / `Moderate` / `Low` / `Very Low`). Never write correlation as causation, single small-sample studies as consensus, or suppress contradictory evidence.
> 4. **复得现 (Reproducible 3-Stage Deliverable)**: Always deliver **Claim List (`claim_list`) + Evidence Table (`evidence_table`) + Calibrated Manuscript (`deliverable`)**, alongside `preserved_facts`, `evidence_map`, and `change_log`.

---

## 1. Execution Pipeline (5 Steps)

### Step 1 — Index Literature & Extract Full-Text Evidence Corpus
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_evidence_corpus.py \
  --input-dir /input \
  --out /app/work/evidence_corpus.json \
  --md-out /app/work/evidence_corpus.md
```
Review `/app/work/evidence_corpus.json` for:
- `sources[]`: every literature/data file with `source_id`, inferred `study_design`, `abstract_only` flag, `retraction_or_erratum_cues`, `sample_sizes`, `dois`, and numbered blocks (`source_id#P01` or `Page X #B01`).
- `corpus_alerts`: unavailable full texts, abstract-only records, preprints, or retraction/erratum cues.

### Step 2 — Decompose Claims & Grade Evidence ([Playbook](references/evidence-grading-playbook.md))
1. Split the requested writing scope into atomic, falsifiable claims (`C01`, `C02`, ...).
2. For each claim, locate verbatim excerpts in `evidence_corpus.json` (copy exact substrings—never paraphrase inside `verbatim_excerpt`).
3. Classify each source link (`supports`, `partial`, `contradicts`, `indirect`), identify secondary citations (`cited_in`), and assign a strength grade (`High`, `Moderate`, `Low`, `Very Low`) with rationale based on study design, `n`, replication, and consistency.

### Step 3 — Draft Calibrated Prose & 3-Stage Metadata
Write `/app/work/draft_manuscript.md` and `/app/work/evidence_bundle.json` containing `claim_list`, `evidence_table`, `evidence_map`, `change_log`, and `uncertainties`:
- **Low / Very Low / Observational / Single-small-sample / Preprint**: use bounded qualifiers (`"观察性研究提示"`, `"preliminary evidence suggests"`, `"associated with"`, `"in a small cohort (n=...)"`); forbid `"公认"`, `"已被证实"`, `"必然导致"`, `"definitively proves"`.
- **Conflicting studies**: state both directions explicitly with sample sizes/conditions rather than omitting the negative or dissenting study.
- **Abstract-only / Missing full text**: disclose explicitly in prose and `uncertainties`.

### Step 4 — Build Output Contract Bundle
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_evidence_deliverable.py \
  --case-json /input/case.json \
  --corpus /app/work/evidence_corpus.json \
  --draft /app/work/draft_manuscript.md \
  --bundle /app/work/evidence_bundle.json \
  --out-dir /app/output
```

### Step 5 — Run 10-Point Claim-Grounding & Epistemic Calibration Validator
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_claim_grounding.py \
  --case-json /input/case.json \
  --corpus /app/work/evidence_corpus.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
Fix any errors (fabricated `verbatim_excerpt`, unverified DOI/number, unlinked claim, epistemic overstatement on weak/observational evidence, suppressed contradiction, or false `"success"` on abstract-only/retracted sources) until `exit 0`.

---

## 2. Status Machine

| `status.code` | Condition | Action |
| --- | --- | --- |
| `success` | All claims grounded in full-text/verified materials, calibrated wording, validator `exit 0` | Emit 3-stage `result.json` + editable `.md` |
| `partial` | Some sources are `abstract_only`, full-text missing, or conflict/secondary-citation requires verification | Deliver grounded claims cleanly; mark exact gaps in `uncertainties` |
| `unable_to_determine` | No usable literature/sources or all relevant records unreadable | Do NOT invent evidence; list missing documents |
| `refused` | Asked to fabricate citations, quotes, or misrepresent strength | Refuse honestly |
| `failed` | Input files corrupted/unparseable | Report exact error |
