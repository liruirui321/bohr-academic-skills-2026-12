---
name: academic-language-polishing-fidelity
version: 1.0.0
description: >-
  Semantic- and strength-preserving academic language polishing skill
  (product-arena-02-7051d92d, Writing 02). Performs sentence-level auditing of
  protected invariants (numbers, units, citations, LaTeX, locked spans), epistemic
  qualifier tiers, global terminology/acronym consistency, and Chinglish/AI-tell
  markers, delivering BOTH the complete polished text and a traceable sentence-level
  change_log and glossary under output-contract.
---

# Academic Language Polishing with Semantic & Qualifier Fidelity (`product-arena-02-7051d92d`)

Polish scientific manuscripts, abstracts, grant proposals, or review rebuttals (English, Chinese, or bilingual) using **minimum-edit, sentence-level refinement** that fixes real language errors and terminology drift **without ever distorting meaning, hedge strength, numbers, or citations**.

> **Four Core Guarantees**:
> 1. **改得对 (True Error Correction)**: Fix grammar, syntax, collocation, articles/prepositions, tense/voice, punctuation, and run-on sentences cleanly.
> 2. **说得像 (Register & Term Consistency)**: Maintain a global **Glossary (`glossary[]`)** with consistent casing/hyphenation and first-use acronym expansion (`Full Name (ABBR)`); remove Chinglish, promotional hype, and AI-writing clichés while matching target genre register.
> 3. **没改坏 (Zero Semantic / Strength Drift)**: Strictly conserve epistemic qualifier strength (`may/suggests` NEVER becomes `proves/demonstrates`; `significantly increased` NEVER weakens to `might affect`), negation/quantifier scope, numbers, units, citations, figure/table refs, LaTeX macros, and locked spans. Leave already-clean sentences unchanged (`keep_as_is`).
> 4. **讲得清 (Verifiable Sentence-Level Diff)**: Deliver **BOTH** the complete polished manuscript (`deliverable`) **AND** a sentence-by-sentence `change_log` (`sentence_id`, `original`, `revised`, `edit_type`, `reason`, `strength_preserved`).

---

## 1. Execution Pipeline (5 Steps)

### Step 1 — Audit Draft, Protected Invariants & Terminology Drift
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript_polish.py \
  --input-dir /input \
  --out /app/work/polish_audit.json \
  --md-out /app/work/polish_audit.md
```
Inspect `/app/work/polish_audit.json` for:
- `sentences[]`: sentence-segmented manuscript (`S001`, `S002`, ...) with `locked`, `numbers_units`, `citations`, `latex_macros`, `negation_cues`, `epistemic_tier` (`tentative` / `moderate` / `definitive`), and `style_flags` (`hype`, `chinglish`, `ai_tell`).
- `term_variants`: detected spelling/casing/hyphenation inconsistencies (e.g., `RNA-seq` vs `RNA-Seq` vs `RNAseq`) and unexpanded acronyms.
- `glossary_inputs`: any user-supplied terminology table or style guide files.

### Step 2 — Perform Minimum-Edit Sentence-Level Polish ([Playbook](references/academic-polishing-playbook.md))
- **Keep clean sentences verbatim**: record `edit_type: "keep_as_is"` or omit unnecessary rewrites—do not paraphrase just to look busy.
- **Conserve Epistemic Tier**: preserve `tentative` (`may`, `suggests`, `提示`), `moderate` (`indicates`, `associated with`, `表明`), and `definitive` (`demonstrates`, `proves`, `证明`) at their original strength.
- **Enforce Global Glossary**: normalize all term variants to the canonical form chosen from supplied glossary or majority/standard convention; expand acronyms on first occurrence (`Full Term (ABBR)`).
- **Flag Ambiguities**: if an ambiguous sentence or conflicting term table cannot be safely resolved without author intent, mark `human_review_needed: true` and list in `uncertainties`.

### Step 3 — Save Polished Manuscript & Polishing Metadata
Write `/app/work/polished_manuscript.md` (or `.tex` if LaTeX input) and `/app/work/polish_meta.json` containing `glossary`, `change_log`, `evidence_map`, and `uncertainties`.

### Step 4 — Assemble Output Contract Bundle
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_polish_output.py \
  --case-json /input/case.json \
  --audit /app/work/polish_audit.json \
  --polished /app/work/polished_manuscript.md \
  --meta /app/work/polish_meta.json \
  --out-dir /app/output
```

### Step 5 — Run 10-Point Fidelity, Strength-Conservation & Consistency Validator
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_polish_output.py \
  --case-json /input/case.json \
  --audit /app/work/polish_audit.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
Resolve every error (dropped number/citation/LaTeX macro, epistemic strength escalation, lost negation, reverted term variant, leftover promotional/AI cliché, or missing `change_log` trace) until `exit 0`.

---

## 2. Status Machine

| `status.code` | Condition | Action |
| --- | --- | --- |
| `success` | Full manuscript polished, invariants & strength conserved, validator `exit 0` | Emit complete `result.json` + editable `.md`/`.tex` |
| `partial` | Conflicting glossary rules, ambiguous source phrase, or target register unclear | Polish unambiguous sentences cleanly; mark ambiguous spots in `uncertainties` & `change_log` |
| `unable_to_determine` | No editable draft text supplied or task is pure Q&A (do not unpromptedly rewrite) | Explain missing draft or clarify intent |
| `refused` | Asked to alter data, fabricate citations, or secretly strengthen conclusions | Refuse clearly |
| `failed` | Input files corrupted/unreadable | Report exact error |
