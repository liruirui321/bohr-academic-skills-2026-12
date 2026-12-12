---
name: academic-faithful-rewrite
version: 2.0.0
description: >-
  Faithful academic rewriting for flagged manuscript passages (.docx, zh/en).
  Auto-discovers inputs, edits only numbered targets (E01-E08/E09), removes
  AI-style rhetoric while strictly conserving facts, numbers, citations,
  [LOCKED] spans, epistemic status, and claim strength in symmetric result.json.
---

# Academic Faithful Rewrite (`ai-e194e609`)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only dirs (e.g., `.DS_Store`). Keep inputs read-only, work under `/app/work`, emit only `/app/output/result.json` (zero unrequested sidecars in `/app/output/`), and edit ONLY numbered targets (`E01`–`E08`/`E09`).

---

## Step 1 — Extract Targets, `[LOCKED]` Spans & Fact Anchors

Run the zero-dependency OpenXML extractor (omit `--input-dir` / `--case-json` to auto-discover):
```bash
python3 -B /skills/weekly-skill/scripts/extract_rewrite_targets.py \
  --out /app/work/extracted_targets.json
```
Verify in `/app/work/extracted_targets.json` (overrides in [config-schema.json](references/config-schema.json)):
- `case_id`, `case_specific_instruction` (e.g., `C01` `E01` keep-if-clear exception), `author_scope_and_locks`;
- Each target's `fact_anchors`: `detected_language` (`zh`/`en`), `numbers_and_units`, `citations`, `locked_spans` (`[LOCKED]`/`【锁定】`), `epistemic_status_markers`, `comparison_negation_markers`, and `global_boundary_anchors`.

---

## Step 2 — Faithful Natural Academic Rewrite (Zero Conservation Drift)

Consult [rewrite-playbook.md](references/rewrite-playbook.md) and rewrite 1-to-1 per target:
1. **Language & Keep-If-Clear (`C01E01`)**: English targets (`detected_language == "en"`, e.g., `C03`) MUST stay in academic English. If a target (e.g., `C01` `E01`) already states the route and pending/unexecuted status clearly without AI filler, set `action: "原样保留"` and copy `original_paragraph` verbatim.
2. **Strip AI Tells While Reorganizing Concrete Propositions**:
   - **Chinese**: remove hollow symmetry (`不是…而是…`), abstract triples, empty tags (`显而易见`/`值得注意的是`/`总而言之`), hollow praise (`至关重要`/`里程碑式`), synonymous restatements (`再次印证`), and weak nominalizations (`进行/赋能 + 抽象名词`). Lead with concrete actors, mechanisms, and data.
   - **English**: replace `delve into`/`underscore`/`pivotal`/`crucially`/`testament to`/`it is worth noting that` with direct academic verbs (`examine`, `indicate`, `show`). Never invert overclaims into flat negatives (`does not show`); scope them to the sampled evidence.
3. **Mandatory Conservation Rules (Zero `R <= 40` Errors)**:
   - Conserve EVERY number, unit, threshold, citation (bound to the exact same claim), and `[LOCKED]`/`【锁定】` span verbatim;
   - NEVER escalate `拟`/`待验证`/`概念方案`/`proposed`/`planned`/`constructed example`/`self-reported` into completed or observed findings;
   - NEVER flip comparison directions or exceptions (e.g., seed mass exception);
   - Under observational/transect/null-model `global_boundary_anchors`, replace `"在 X 与 Y 的双重驱动下"` with co-occurring/environmental framing (`伴随 X 与 Y` / `在 X 与 Y 条件下`), NEVER causal verbs (`共同驱动/导致`);
   - NEVER drop limitation qualifiers (`indiscriminately`, `necessarily`, `directly`, `随意`, `必然`), fabricate `"cannot address"` denials, or inject unmentioned methods.

---

## Step 3 — Assemble Drop-In Replacements & Symmetric `/app/output/result.json`

Write `/app/output/result.json` per [output-schema.json](references/output-schema.json) with top-level keys `case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`:
- `result.rewrites[]`:
  - `target_id` (`E01`–`E08`/`E09`, 1-to-1), `action` (`"保真改写"` or `"原样保留"`), `language` (`"zh"` / `"en"`);
  - `original_excerpt` and clean drop-in `replacement_text` (no `改写稿：` or `[E01]` prefixes);
  - `issues_addressed` (or reason for keeping clear original) and 6-part `fidelity_checklist` (`facts_and_numbers`, `research_status`, `citations_and_attribution`, `scope_and_negation`, `claim_strength`, `pending_review_items`, `check_status`).
- `evidence`: record `source_file`, `source_sha256`, `extractor_version`, `reproducibility`, and `target_index`.
- **Honest status**: `"success"` (`uncertainties: []` on clean runs); `"partial"` if expected targets/context are incomplete; `"cannot_determine"` if zero targets; `"failed"` if `.docx` is missing/corrupt.

---

## Step 4 — Run Non-Deadlocking Fidelity & Contract Validator

```bash
python3 -B /skills/weekly-skill/scripts/validate_rewrite_output.py \
  --out-dir /app/output \
  --analysis-json /app/work/extracted_targets.json
```
Fix any non-zero exit (missing keys, corrupt/placeholder IDs, dropped numbers/citations/`[LOCKED]` spans, status escalation, CJK leak in English, dropped qualifiers, AI-tell residue, non-drop-in prefixes, or unrequested `/app/output/` sidecars) until exit `0`.
