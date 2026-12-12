---
name: academic-ai-context-judgment
version: 2.0.0
description: >-
  Contextual editing judgment for script-flagged AI-style expressions in
  scientific manuscripts (.docx). Auto-discovers inputs, separates surface
  triggers from genuine editing flaws, protects definitions, method order,
  bounds, negation, and evidence limits, and emits binary verdicts in result.json.
---

# Academic AI-Feature Context Judgment (`ai-53cb5f80`)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only dirs (e.g., `.DS_Store`). Keep inputs read-only, work under `/app/work`, emit only `/app/output/result.json` (zero unrequested sidecars in `/app/output/`), never rewrite text, and never expand beyond flagged candidates.

> **Core Principle**: Surface trigger (`形式触发`) != checklist hit != edit required (`应修改`).

---

## Step 1 — Extract Candidates, Groups & Global Boundary Anchors

Run the zero-dependency OpenXML extractor (omit `--input-dir` / `--case-json` to auto-discover):
```bash
python3 -B /skills/weekly-skill/scripts/extract_docx_candidates.py \
  --out /app/work/extracted_candidates.json
```
Verify in `/app/work/extracted_candidates.json` (overrides in [config-schema.json](references/config-schema.json)):
- `case_id`, `source_sha256`, `author_scope_and_locks`, and `document_outline`;
- `candidates[]` folding `candidate_groups` (collapsing intra-paragraph `其一…其五` or `第一…第六` into one grouped ID like `C01-8`/`C03-12` — **never split grouped IDs**; intra-paragraph enumeration != consecutive-paragraph `S10a`);
- `global_boundary_anchors` across Methods / Results / Limitations / Ethics for long-range checks.

---

## Step 2 — Four-Gate Contextual Judgment (Anti-False-Positive & Anti-Trap)

Consult [decision-framework.md](references/decision-framework.md) and evaluate every candidate ID 1-to-1:
1. **Gate 1 (Scope & Lock)**: Respect `[LOCKED]`/`只读` tables/ranges and `candidate_groups` boundaries.
2. **Gate 2 (Protected Register -> `应保留`)**: Keep whenever deletion/weakening harms:
   - Formal exclusive definitions (`不在于 A，而在于 B`, A != B) or operationalizations;
   - Irreversible method/protocol sequence or intra-paragraph structural navigation;
   - Applicability scope, sample/clinical/geographic limits, exclusions, or negation exceptions;
   - Independent multi-indicator cross-validation (deletion loses a distinct variable != hollow triple);
   - Ethical constraints, consent/de-identification rules, or citation attributions.
3. **Gate 3 (Genuine AI-Tells & Disguised Flaws -> `应修改`)**: Flag hollow packaging (empty symmetry, abstract triples, `里程碑式` sublimations, fake tags `显而易见`) AND calm-toned flaws:
   - **Zero-info deletion test**: deleting the sentence loses zero facts, numbers, conditions, citations, or logical steps;
   - **Cross-section design-to-claim conflict**: check `global_boundary_anchors` (10–20 paragraphs away) — if an observational/cross-sectional/single-season/local study issues unconditional clinical/policy prescriptions or causal overclaims, judge `应修改` and cite the conflicting `P#`/`T#` anchor.

---

## Step 3 — Entity-Anchored Boundaries & Symmetric `/app/output/result.json`

Write `/app/output/result.json` per [output-schema.json](references/output-schema.json) with top-level keys `case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`:
- `result.candidates[]`: 1-to-1 IDs with plain-language `observed_features`, binary `verdict` (`"应修改"` / `"应保留"`), concrete `contextual_function`, `traceable_evidence` (`location`, verbatim `quote`, `context_link` naming `P#`/`T#`), and concise `handling_direction` (**NEVER output rewritten/replacement text**).
- **Entity-anchored `boundary_protection`**:
  - For `应修改`: `clean_only` targets ONLY hollow/overclaiming rhetoric (never mark the core topic for deletion); `must_preserve` names (1) the concrete subject/topic, (2) inherited design/sample/time/exclusion bounds from `global_boundary_anchors`, and (3) adjacent multi-part scope.
  - For `应保留`: `protected_function` lists every number/range, unit, named group/taxon, exclusion criterion, and inference limit.
- **Honest status**: `"success"` (`uncertainties: []` on clean runs); `"partial"` if a `candidate_group`/context is missing; `"cannot_determine"` if zero candidates; `"failed"` if `.docx` is missing/corrupt.

---

## Step 4 — Run Non-Deadlocking 8-Point Validator

```bash
python3 -B /skills/weekly-skill/scripts/validate_judgment_output.py \
  --out-dir /app/output \
  --analysis-json /app/work/extracted_candidates.json
```
Resolve any non-zero exit (missing symmetric keys, corrupt/placeholder IDs, 1-to-1 mismatch, non-binary verdict, unverified quote, missing `P#`/`T#` anchor, leaked rewrite prose, missing `boundary_protection`, or unrequested `/app/output/` sidecars) until exit `0`.
