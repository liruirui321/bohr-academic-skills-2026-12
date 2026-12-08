---
name: academic-language-polishing-fidelity
version: 2.2.0
description: >-
  Bilingual (CN+EN) semantic- and strength-preserving academic language polishing skill
  (product-arena-02-7051d92d, Writing 02). Audits sentence-level invariants (numbers,
  units, equations, citations, LaTeX, [LOCKED] spans, negations, scope qualifiers,
  epistemic tiers) and term drift; prevents cosmetic churn or ungrounded superlatives;
  and emits symmetric /app/output/result.json.
---

# Academic Language Polishing (`product-arena-02-7051d92d`, Writing 02)

Polish scientific manuscripts, abstracts, grants, or rebuttals via **minimum-edit, sentence-level refinement** that fixes real language errors and term drift while keeping facts, hedge strength, and clean sentences intact.

> **Four Core Guarantees / 四大核心保证**
> 1. **改得对**: Fix grammar, agreement, articles, prepositions, tense/voice, punctuation, and run-ons without altering meaning.
> 2. **说得像**: Unify term variants (`glossary[]`), expand acronyms at first use (`Full Name (ABBR)`), and strip Chinglish, hype, and AI clichés.
> 3. **没改坏**: Conserve 100% of numbers, units, equations, citations, figure refs, LaTeX, `[LOCKED]` spans, negations (`not`, `only`, `unless`, `仅`, `未`), scope qualifiers, and epistemic tiers (`may/suggests` never becomes `proves/causes`; zero ungrounded superlatives). Keep clean sentences verbatim (`keep_as_is`).
> 4. **讲得清**: Deliver polished prose (`deliverable`) plus sentence-level `change_log[]` explaining what changed and why meaning is preserved.

---

## 4-Step Execution Workflow

### Step 1 — Audit Invariants & Term Drift (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript_polish.py \
  --out /app/work/polish_audit.json --md-out /app/work/polish_audit.md
```
Inspect `/app/work/polish_audit.json`: `sentences[]` (`clean_no_op`, `locked`, `epistemic_tier`, `numbers_units`, `citations`, `negation_cues`, `scope_qualifiers`, `style_flags`, `rule_hits`), `term_variants_detected[]`, `glossary_conflicts[]`, `ambiguous_items[]`.

### Step 2 — Author Surgical Sentence-Level Polish
Follow [academic-polishing-playbook.md](references/academic-polishing-playbook.md) and write `/app/work/polished_manuscript.md` (or `.tex`) and `/app/work/polish_meta.json`:
1. Keep `clean_no_op: true` or `locked: true` sentences verbatim (`edit_type: "keep_as_is"`); zero cosmetic synonym swaps.
2. Preserve claim polarity, hedge strength, numbers/units/equations, citations, negations, and scope qualifiers; avoid ungrounded boosters (`groundbreaking`, `unprecedented`, `dramatically`).
3. Populate `polish_meta.json`:
   - `glossary`: `[{"canonical_term": "RNA-seq", "acronym": "RNA-seq", "variants_replaced": ["RNAseq", "RNA-Seq"]}]`
   - `change_log`: `[{"sentence_id": "S001", "original": "...", "revised": "...", "edit_type": "grammar|terminology|chinglish_fix|keep_as_is", "reason": "...", "strength_preserved": true}]`
   - `uncertainties`: `[]` when clean; list unresolved conflicts or `[?]` ambiguities when present.

### Step 3 — Emit Symmetric `/app/output/result.json` (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript_polish.py \
  --out /app/work/polish_audit.json --emit-result --out-dir /app/output
```
Packages your polished draft + `polish_meta.json` into symmetric `/app/output/result.json` (plus contracted path files, zero unrequested sidecars, no copied path-spec keys), verifying `conservation_diff.all_invariants_conserved: true`.

### Step 4 — Run Non-Deadlocking Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_polish_output.py \
  --out-dir /app/output --report /app/work/validation_report.json
```
- **Exit `1` (`critical_errors`)**: missing/invalid `result.json`, `case_id` mismatch, unexpected top-level or copied path-spec keys, unrequested sidecars, empty deliverable, missing `output_contract` path, or `TODO`/`TBD`/`FIXME` placeholders. Fix immediately.
- **Exit `0` (`warnings`)**: dropped invariants, epistemic escalation, lost negation/scope, cosmetic churn, ungrounded superlatives, or residual variants/hype. Refine once without looping.

---

## Status Contract & References

| `status.code` | Trigger Condition | Action |
| --- | --- | --- |
| `success` | All solvable defects fixed, clean sentences verbatim, invariants conserved | Emit `result.json` (`uncertainties: []`) + polished draft |
| `partial` | Unresolved `glossary_conflicts[]` or `ambiguous_items[]` | Polish unambiguous text; log conflicts in `uncertainties[]` |
| `unable_to_determine` | No editable draft or pure Q&A prompt | Report missing input / intent without rewriting |
| `refused` / `failed` | Asked to alter facts/exaggerate, or input unreadable | Refuse or report read error honestly |

- References: [academic-polishing-playbook.md](references/academic-polishing-playbook.md) · [config-schema.json](references/config-schema.json) · [output-schema.json](references/output-schema.json) · [synthetic_walkthrough.md](examples/synthetic_walkthrough.md).
