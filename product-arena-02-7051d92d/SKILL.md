---
name: academic-language-polishing-fidelity
version: 2.0.0
description: >-
  Bilingual (CN+EN) semantic- and strength-preserving academic language polishing skill
  (product-arena-02-7051d92d, Writing 02). Auto-discovers manuscripts/glossaries; audits
  sentence-level invariants (numbers, units, citations, LaTeX, locked spans, negation,
  epistemic tiers) and term variants; computes deterministic conservation diffs; dynamically
  honors output_contract into /app/output/result.json without validator deadlocks.
---

# Academic Language Polishing with Semantic & Qualifier Fidelity / 学术语言保真润色 (`product-arena-02-7051d92d`)

Polish scientific manuscripts, abstracts, grant proposals, or review rebuttals (English, Chinese, or bilingual) via **minimum-edit, sentence-level refinement** that fixes real language errors and terminology drift **without distorting meaning, hedge strength, numbers, or citations**.

> **Four Core Guarantees / 四大核心保证**
> 1. **改得对 (True Error Correction)**: Fix grammar, syntax, collocation, articles/prepositions, tense/voice, punctuation, and run-on sentences cleanly.
> 2. **说得像 (Register & Term Consistency)**: Maintain a global **Glossary (`glossary[]`)** with consistent casing/hyphenation and first-use acronym expansion (`Full Name (ABBR)`); eliminate Chinglish, hype, and AI-tell clichés while matching target register.
> 3. **没改坏 (Zero Semantic / Strength Drift)**: Strictly conserve epistemic qualifier strength (`may/suggests` NEVER escalates to `proves/demonstrates`; `significantly increased` NEVER weakens to `might affect`), negation/quantifier scope (`not`, `only`, `unless`, `仅`, `未`), numbers, units, citations, figure/table refs, LaTeX macros, and locked spans. Leave already-clean sentences verbatim (`keep_as_is`).
> 4. **讲得清 (Verifiable Sentence-Level Diff)**: Deliver **BOTH** the complete polished text (`deliverable`) **AND** a sentence-level `change_log` + deterministic `conservation_diff`.

---

## Fast 4-Step Execution Workflow / 四步高效工作流

### Step 1 — Audit Draft, Protected Invariants & Term Drift (`< 1s`)
Run the auto-discovering auditor (automatically checks `/input`, `/app/input`, `./input`, or `cwd`, and tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript_polish.py \
  --out /app/work/polish_audit.json \
  --md-out /app/work/polish_audit.md
```
Inspect `/app/work/polish_audit.json`:
- `sentences[]`: `S001`, `S002`, ... with `locked`, `numbers_units`, `citations`, `figure_table_refs`, `latex_macros`, `negation_cues`, `epistemic_tier` (`tentative` / `moderate` / `definitive` / `neutral`), and `style_flags` (`hype`, `chinglish`, `ai_tell`).
- `term_variants_detected[]`: spelling/casing/hyphenation inconsistencies (e.g., `RNAseq` vs `RNA-Seq` vs `RNA-seq`).
- `glossary_inputs[]`: any supplied terminology table or style guide files.

---

### Step 2 — Perform Minimum-Edit Polish & Write Draft Metadata
Follow [academic-polishing-playbook.md](references/academic-polishing-playbook.md) and write `/app/work/polished_manuscript.md` (or `.tex` for LaTeX input) plus `/app/work/polish_meta.json`:

| Rule / 规则 | Do / 应当 | Do NOT / 禁止 |
| --- | --- | --- |
| **Minimal Edit** | Keep clean sentences verbatim (`edit_type: "keep_as_is"`) | Rewrite whole paragraphs just to sound different |
| **Epistemic Tier** | Preserve `tentative` / `moderate` / `definitive` strength | Upgrade `may suggest` to `proves/demonstrates`, or weaken `P<0.01` findings |
| **Global Glossary** | Normalize variants to canonical form; expand acronyms at first use | Leave mixed variants (`RNAseq` and `RNA-Seq`) or conflict silently |
| **Ambiguities** | Mark ambiguous sentences or conflicting term rules in `uncertainties[]` | Guess author intent on ambiguous technical claims |

`/app/work/polish_meta.json` structure:
```json
{
  "glossary": [{"canonical_term": "RNA-seq", "acronym": "RNA-seq", "variants_replaced": ["RNAseq", "RNA-Seq"]}],
  "change_log": [
    {
      "sentence_id": "S001",
      "original": "...",
      "revised": "...",
      "edit_type": "grammar|terminology|chinglish_fix|ai_tell_fix|keep_as_is",
      "reason": "...",
      "strength_preserved": true
    }
  ],
  "uncertainties": []
}
```

---

### Step 3 — Assemble `/app/output/result.json` & Conservation Diff (`< 1s`)
Run the builder to write `/app/output/result.json`, `/app/output/polished_manuscript.md`, dynamically honor **every** field/path in `case.json`'s `output_contract`, and compute `conservation_diff`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_polish_output.py \
  --out-dir /app/output
```
Inspect `conservation_diff` inside `/app/output/result.json`:
- Verify `numbers_units_dropped`, `citations_dropped`, `figure_refs_dropped`, `latex_macros_dropped`, `locked_spans_modified`, and `hedge_escalations` are all empty (`[]`), and `all_invariants_conserved: true`.

---

### Step 4 — Run Non-Deadlocking Diagnostic Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_polish_output.py \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
- `critical_errors` (causes `exit 1`): missing/invalid `/app/output/result.json`, empty deliverable, `case_id` mismatch, missing required `output_contract` path file, or `TODO`/`TBD`/`FIXME` placeholders. Fix immediately if non-empty.
- `warnings` (advisory only, `exit 0`): dropped invariants, epistemic escalation, lost negation cue, leftover glossary variants, or residual hype/AI clichés. Review and fix genuine issues once without entering a blocking retry loop.

---

## Status Machine & Output Contract / 状态机与输出契约

| `status.code` | Condition | Required Action |
| --- | --- | --- |
| `success` | Full manuscript polished, invariants & hedge strength conserved, glossary unified | Emit `/app/output/result.json` + editable `.md`/`.tex` |
| `partial` | Conflicting glossary rules, ambiguous source phrase, or target register unclear | Polish unambiguous sentences cleanly; flag ambiguous items in `uncertainties[]` |
| `unable_to_determine` | No editable draft text supplied or task is pure Q&A (do not rewrite unprompted) | Explain missing draft or clarify intent |
| `refused` | Asked to alter data, fabricate citations, or secretly strengthen conclusions | Refuse clearly and explain boundary |
| `failed` | Input files corrupted/unreadable | Report exact file path and read error |

- **Output Paths**: `/app/output/result.json` + `/app/output/polished_manuscript.md` (and any custom path in `output_contract`).
- **References**: [academic-polishing-playbook.md](references/academic-polishing-playbook.md) | [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
