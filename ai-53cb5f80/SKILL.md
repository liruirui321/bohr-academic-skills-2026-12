---
name: academic-ai-context-judgment
version: 2.2.0
description: >-
  Contextual editing judgment for script-flagged AI-style expressions in
  scientific manuscripts (.docx). Auto-discovers inputs, detects cross-section
  context conflicts, builds a multi-source provenance matrix and ambiguity grade,
  protects definitions/bounds/negation, and emits result.json + Markdown report.
---

# Academic AI-Feature Context Judgment (`ai-53cb5f80`)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only dirs (e.g., `.DS_Store`, `._*`). Keep inputs read-only, work under `/app/work`, emit only `/app/output/result.json` (zero unrequested sidecars in `/app/output/`), never rewrite text, and never expand beyond flagged candidates.

> **Core Principle**: Surface trigger (`形式触发`) != checklist hit != edit required (`应修改`).

---

## Step 1 — Extract Candidates, Provenance Matrix & Context Conflicts

Run the zero-dependency OpenXML extractor (omit `--input-dir` / `--case-json` to auto-discover):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_docx_candidates.py \
  --out /app/work/extracted_candidates.json --md-out /app/work/judgment_report.md
```
Verify in `/app/work/extracted_candidates.json` (overrides in [config-schema.json](references/config-schema.json)):
- `case_id`, `source_sha256`, `author_scope_and_locks`, `section_summary`, and `global_boundary_anchors`;
- `candidates[]` folding `candidate_groups` (`C01-8`/`C03-12` — **never split grouped IDs**) with `ambiguity_grade` (`high`/`medium`/`low`), `protected_register_cues`, `cross_section_conflicts`, and `provenance_matrix[]`.

---

## Step 2 — Four-Gate Contextual Judgment (Anti-False-Positive & Anti-Trap)

Consult [decision-framework.md](references/decision-framework.md) and evaluate every candidate ID 1-to-1, prioritizing `ambiguity_grade == "high"`:
1. **Gate 1 (Scope & Lock)**: Respect `[LOCKED]`/`只读` tables/ranges and `candidate_groups` boundaries.
2. **Gate 2 (Protected Register -> `应保留`)**: Keep whenever deletion/weakening harms:
   - Formal exclusive definitions (`不在于 A，而在于 B`, A != B) or operationalizations;
   - Irreversible method/protocol sequence or intra-paragraph structural navigation;
   - Applicability scope, sample/clinical/geographic limits, exclusions, or negation exceptions;
   - Independent multi-indicator cross-validation (deletion loses a distinct variable != hollow triple);
   - Ethical constraints, consent/de-identification rules, or citation attributions.
3. **Gate 3 (Genuine AI-Tells & Cross-Section Conflicts -> `应修改`)**: Flag hollow packaging (empty symmetry, abstract triples, `里程碑式` sublimations, fake tags `显而易见`) AND calm-toned flaws:
   - **Zero-info deletion test**: `zero_info_deletion_flag == true` — deleting loses zero facts, numbers, conditions, citations, or logical steps;
   - **Cross-section design-to-claim conflict**: inspect `cross_section_conflicts` & `global_boundary_anchors` (10–20 paragraphs away) — if an observational/cross-sectional/single-season/local study issues unconditional clinical/policy prescriptions or causal overclaims, judge `应修改` and cite the conflicting `P#`/`T#` anchor.

---

## Step 3 — Entity-Anchored Boundaries & Symmetric `/app/output/result.json`

Write `/app/output/result.json` per [output-schema.json](references/output-schema.json) with top-level keys `case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties` (strict RFC-8259 JSON, no `NaN`):
- `result.candidates[]`: 1-to-1 IDs with plain-language `observed_features`, binary `verdict` (`"应修改"` / `"应保留"`), section-grounded `contextual_function`, `traceable_evidence` (`location`, verbatim `quote`, `context_link` naming `P#`/`T#`), and `handling_direction` (**NEVER output rewritten text**).
- **Entity-anchored `boundary_protection`** (reject generic placeholders):
  - `应修改`: `clean_only` targets ONLY hollow/overclaiming rhetoric; `must_preserve` names concrete topic + inherited design/sample/time/exclusion bounds from `global_boundary_anchors`.
  - `应保留`: `protected_function` lists every number/range, unit, named group/taxon, exclusion, and inference limit.
- **Honest status**: `"success"` (`uncertainties: []` on clean runs); `"partial"` if a `candidate_group`/context is missing; `"cannot_determine"` if zero candidates; `"failed"` if `.docx`/JSON is missing/corrupt.

---

## Step 4 — Run Non-Deadlocking 9-Point Validator

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_judgment_output.py \
  --out-dir /app/output --extracted /app/work/extracted_candidates.json
```
Resolve any non-zero exit (corrupt/non-RFC8259 JSON, corrupt/placeholder IDs, 1-to-1 mismatch, non-binary verdict, unverified quote, missing `P#`/`T#` anchor, leaked rewrite prose, generic `boundary_protection`, or `/app/output/` sidecars) until exit `0`.
