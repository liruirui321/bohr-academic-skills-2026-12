---
name: academic-faithful-rewrite
version: 2.2.0
description: >-
  Faithful academic rewriting for flagged manuscript passages (.docx, zh/en).
  Auto-discovers inputs, extracts exact numbers/units, statistical tests,
  technical codes, citations, [LOCKED] spans, and hedges, runs side-by-side
  factual-anchor diff audit, and emits clean drop-in rewrites in result.json.
---

# Academic Faithful Rewrite (`ai-e194e609`)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only dirs (`.DS_Store`, `._*`). Keep inputs read-only, work under `/app/work`, emit only `/app/output/result.json` (zero sidecars in `/app/output/`), and edit ONLY `E01`–`E08`/`E09`.

---

## Step 1 — Extract Targets, `[LOCKED]` Spans & Exact Factual Anchors

Run the zero-dependency OpenXML extractor (omit `--input-dir` / `--case-json` to auto-discover):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_rewrite_targets.py \
  --out /app/work/extracted_targets.json --md-out /app/work/rewrite_audit.md
```
Verify in `/app/work/extracted_targets.json` (overrides in [config-schema.json](references/config-schema.json)):
- `case_id`, `case_specific_instruction` (`C01` `E01` keep-if-clear), `observational_context`, `author_scope_and_locks`;
- `fact_anchors`: `detected_language` (`zh`/`en`), `numbers_and_units`, `statistical_tests`, `technical_codes` (`IP66`/`δ13C`), `citations`, `locked_spans`, `epistemic_status_markers`, `hedge_qualifiers`, `comparison_negation_markers`.

---

## Step 2 — Faithful Natural Academic Rewrite (Zero Conservation Drift)

Consult [rewrite-playbook.md](references/rewrite-playbook.md) and rewrite 1-to-1:
1. **Language & Keep-If-Clear (`C01E01`)**: Keep `en` targets in academic English. If a target already states the route and pending status clearly without AI filler, set `action: "原样保留"` and copy `original_paragraph` verbatim.
2. **Strip AI Tells While Reorganizing Concrete Propositions**:
   - **Chinese**: remove hollow symmetry (`不是…而是…`), abstract triples, empty tags (`显而易见`/`值得注意的是`/`总而言之`), hollow praise (`至关重要`/`里程碑式`), synonymous restatements (`再次印证`), and weak nominalizations.
   - **English**: replace `delve into`/`underscore`/`pivotal`/`crucially`/`testament to` with direct verbs (`examine`, `indicate`, `show`). Never invert overclaims into flat negatives (`does not show`); scope to sampled evidence.
3. **Mandatory Conservation & Zero Drift Rules**:
   - Conserve EVERY number, unit (no `mm`->`cm`), stat test (`R²`, `P`, `SES`), code, citation, and `[LOCKED]` span verbatim; NEVER add ungrounded numbers;
   - NEVER escalate `拟`/`待验证`/`概念方案`/`proposed`/`planned`/`constructed example`/`self-reported` into completed findings;
   - Under `observational_context.detected == true`, replace `"双重驱动"` with co-occurring framing (`伴随 X 与 Y` / `在 X 与 Y 条件下`), NEVER causal verbs (`共同驱动/导致`);
   - NEVER drop limitation qualifiers (`indiscriminately`, `necessarily`, `directly`, `随意`, `必然`) or fabricate `"cannot address"` denials.

---

## Step 3 — Side-by-Side Audit Ledger & Symmetric `/app/output/result.json`

Write `/app/output/result.json` per [output-schema.json](references/output-schema.json) (`allow_nan=False`) with keys `case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`:
- `result.rewrites[]`: `target_id` (1-to-1), `action` (`"保真改写"`/`"原样保留"`), `language`, `original_excerpt`, drop-in `replacement_text` (no `改写稿：`/`[E01]` prefixes), `issues_addressed`, and 7-field `fidelity_checklist`.
- `result.factual_anchor_audit_ledger`: per-target anchor diff (`conserved`, `dropped_*`, `unit_or_quantity_drift`, `added_ungrounded_numbers`).
- **Honest status**: `"success"` (`uncertainties: []` on clean runs); `"partial"` if targets/context incomplete; `"cannot_determine"` if zero targets; `"failed"` if `.docx`/JSON missing/corrupt.

---

## Step 4 — Run Non-Deadlocking Factual-Anchor Diff & Fidelity Validator

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_rewrite_output.py \
  --out-dir /app/output --extracted /app/work/extracted_targets.json
```

Resolve any exit `1` before delivery:
- Corrupt/NaN JSON, placeholder IDs, 1-to-1 mismatch, or `/app/output/` sidecars;
- Dropped number/unit/stat/code/citation/`[LOCKED]`, or ungrounded new numbers;
- Status escalation, observational causal leap, flat negation flip, dropped qualifier, AI residue, or non-drop-in prefix.

References: [rewrite-playbook.md](references/rewrite-playbook.md) · [config-schema.json](references/config-schema.json) · [output-schema.json](references/output-schema.json) · [m02_walkthrough.md](examples/m02_walkthrough.md).
