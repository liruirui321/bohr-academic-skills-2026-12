---
name: academic-language-polishing-fidelity
version: 2.1.0
description: >-
  Bilingual (CN+EN) semantic- and strength-preserving academic language polishing skill
  (product-arena-02-7051d92d, Writing 02). Audits sentence-level invariants (numbers,
  units, stats, citations, LaTeX, locked spans, negations, scope qualifiers, epistemic
  tiers) and term variants; protects clean sentences from cosmetic churn (no-op guard);
  prevents causal overclaims; and emits /app/output/result.json honoring output_contract.
---

# Academic Language Polishing (`product-arena-02-7051d92d`, Writing 02)

Perform **surgical, meaning-preserving academic prose polish** on manuscripts, abstracts, grant proposals, or rebuttals. Fix real grammar, article/tense agreement, redundancy, awkward collocation, Chinglish, and terminology drift **without altering facts, hedge strength, or clean sentences**; write deliverables to `/app/output` (`result.json` + polished draft, zero unrequested sidecars).

## 4-Step Execution Protocol

### Step 1 — Audit Invariants, Clean No-Ops & Term Drift (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript_polish.py \
  --out /app/work/polish_audit.json \
  --md-out /app/work/polish_audit.md
```
Inspect `/app/work/polish_audit.json`:
- `sentences[]`: `clean_no_op` (`keep_as_is` when already accurate), `locked`, `numbers_units`, `citations`, `figure_table_refs`, `latex_macros`, `negation_cues` (`not significant`, `no benefit`), `scope_qualifiers`, `epistemic_tier` (`tentative`/`moderate`/`definitive`), `rule_hits`, `style_flags`.
- `term_variants_detected[]`, `glossary_inputs[]`, `glossary_conflicts[]`, `ambiguous_items[]`.

### Step 2 — Apply Surgical Minimum-Edit Polish
Write `/app/work/polished_manuscript.md` (or `.tex`) and `/app/work/polish_meta.json` following [academic-polishing-playbook.md](references/academic-polishing-playbook.md):
1. **Accurate-Draft No-Op Protection**: leave sentences with `clean_no_op: true` or `locked: true` verbatim (`edit_type: "keep_as_is"`). Never perform cosmetic synonym swaps.
2. **Strict Anti-Overstatement & Negation Conservation**: preserve `tentative` (`may/suggests`) and `moderate` (`associated with/indicates`) tiers—never escalate them into causal overclaims (`proves/causes/confirms`). Keep 100% of numbers, units, stats, citations, negations (`not significant`, `no benefit`), and scope qualifiers (`preliminary`, `in vitro`, `subgroup`).
3. **Glossary & Register Consistency**: unify term variants to one canonical form, expand acronyms at first use (`Full Name (ABBR)`), remove hype/Chinglish/AI clichés, and record transparent rationale in `change_log[]`.

```json
{
  "glossary": [{"canonical_term": "RNA-seq", "acronym": "RNA-seq", "variants_replaced": ["RNAseq", "RNA-Seq"]}],
  "change_log": [{"sentence_id": "S001", "original": "...", "revised": "...", "edit_type": "grammar|terminology|chinglish_fix|keep_as_is", "reason": "...", "strength_preserved": true}],
  "uncertainties": []
}
```

### Step 3 — Assemble `/app/output/result.json` & Conservation Diff (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_polish_output.py \
  --out-dir /app/output
```
Verify `conservation_diff` has empty `numbers_units_dropped`, `citations_dropped`, `figure_refs_dropped`, `latex_macros_dropped`, `locked_spans_modified`, `hedge_escalations`, `negation_scope_diffs`, and `cosmetic_churn_on_clean_sentences`, with `all_invariants_conserved: true` and all live `output_contract` fields populated.

### Step 4 — Non-Deadlocking Diagnostic Validation (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_polish_output.py \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
- **Exit `1` (`critical_errors`)**: missing/invalid `result.json`, `case_id` mismatch, empty deliverable, missing `output_contract` file, or `TODO`/`TBD`/`FIXME` placeholders. Fix immediately.
- **Exit `0` (`warnings`)**: dropped invariants, causal escalation, lost negation/scope, cosmetic churn on clean sentences, or residual term variants/hype. Review once without deadlocking.

## Status Contract & References

| `status.code` | Trigger Condition | Action |
| --- | --- | --- |
| `success` | All solvable defects fixed, clean sentences kept verbatim, invariants conserved | Emit `result.json` + polished draft |
| `partial` | `glossary_conflicts[]` or `ambiguous_items[]` remain unresolved | Polish unambiguous parts; log conflicts in `uncertainties[]` |
| `unable_to_determine` | No editable draft supplied or pure Q&A prompt (never rewrite unprompted) | Report missing input / intent |
| `refused` | Asked to alter data, fabricate citations, or exaggerate conclusions | Refuse and explain boundary |
| `failed` | Input files unreadable/corrupted | Report path and read error |

- **Playbook & Config**: [academic-polishing-playbook.md](references/academic-polishing-playbook.md) | [config-schema.json](references/config-schema.json)
- **Output Schema & Example**: [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
