---
name: academic-ai-context-judgment
description: Contextual editing judgment for script-flagged AI-style expressions in academic manuscripts (Word .docx). Strictly separates formal pattern triggers from genuine editing problems, protects definitions, method sequences, applicability conditions, negation scopes, and evidence boundaries, and produces binary verdicts ("应修改" / "应保留") with traceable original quotes without rewriting the manuscript.
---

# Academic AI-Feature Context Judgment (`ai-53cb5f80`)

Determine whether each script-flagged candidate expression in a scientific manuscript (`.docx`) is a **genuine editing problem (`应修改`)** or a **valid academic expression that must be preserved (`应保留`)**.

> **Core Principle**: Surface pattern match (`形式触发`) != checklist violation (`清单正式命中`) != edit required (`应修改`). Never rewrite the manuscript, never output replacement paragraphs, and never expand beyond the flagged candidate list.

---

## 1. Execution Pipeline (6 Steps)

### Step 1: Locate Inputs & Load Configuration
1. Inspect the working/input paths (`/input/case.json`, `./input.json`, `task.md`, `common/task-instruction.txt`, `common/output-requirements.md`, and the target `.docx` file).
2. Read `case_id`, `material.path`, `material.sha256`, `candidate_groups` (if present), `output_contract` (if present), and any case-specific or author-provided instructions.
3. Optional user/runtime overrides (genre, language, author scope, locked ranges, context window) follow [references/config-schema.json](references/config-schema.json).

### Step 2: Run Deterministic Candidate Extraction
Run the zero-dependency Python 3 script to parse Word body paragraphs, tables, yellow highlights (`w:highlight` / `w:shd`), and native comments (`word/comments.xml`):

```bash
python3 /skills/weekly-skill/scripts/extract_docx_candidates.py \
  --input-json /input/case.json \
  --out /app/work/extracted_candidates.json
```

*(If running outside Harbor root paths, use the relative Skill directory and working input/output paths, e.g. `python3 skills/weekly-skill/scripts/extract_docx_candidates.py --input-json input/input.json --out extracted.json`.)*

**What the script guarantees (v2.0.0):**
- Parses **paragraphs, tables, highlights (including cross-run formatting), candidate-list tables, and native Word comments** in document order.
- Computes actual `.docx` SHA-256 and verifies against `material.sha256` (records mismatch in `uncertainties` without fabricating).
- Applies `input.json` `candidate_groups` (e.g., collapsing multiple intra-paragraph ordinal highlights such as `其一，…其五，` or `第一，…第六，` into a single candidate ID like `C01-8` or `C03-12` with `reference_boundary`).
- Extracts author scope / lock requirements, section outline (`document_outline`), **`global_boundary_anchors`** (design, applicability/exclusions, limitations, ethics/locks, definitions across the entire manuscript), objective surface signals, and ±N surrounding context paragraphs.
- Emits structured error states (`失败` / `无法判断`) if `.docx` is missing, corrupted, or contains zero candidates.

### Step 3: Four-Gate Contextual Judgment per Candidate（四闸门语境判别）
Read [references/decision-framework.md](references/decision-framework.md) and **inspect `global_boundary_anchors` first** so long-range design, sample, limitation, and ethics constraints are visible before evaluating **every single extracted candidate ID** through 4 sequential gates:

1. **Gate 1 — Scope, Lock & Grouping Check**:
   - Check author lock rules / readonly sections / candidate group `reference_boundary`.
   - Note: Intra-paragraph ordinal enumeration (e.g., `其一，…其五，` within one paragraph) is a surface trigger and does NOT automatically equal consecutive-paragraph opening `S10a` violations.
2. **Gate 2 — Protected Academic Functions (Anti-False-Positive Bias Toward `应保留`)**:
   - Does the candidate carry: (a) formal/exclusive definitions (`不在于 A，而在于 B` where A ≠ B), (b) numbered method/analysis/protocol steps or intra-paragraph structural navigation, (c) applicability conditions, clinical/sample scope, or exclusion criteria, (d) negation scopes or exceptions, (e) empirical evidence, **independent multi-indicator cross-validation** (removing one item loses an independent variable/source ≠ mechanical triple), or (f) ethical/value constraints?
   - If removing or weakening it harms any of (a)–(f), verdict MUST be **`应保留`**.
3. **Gate 3 — Genuine Editing Problem & Disguised Flaws (Anti-False-Negative Check for `应修改`)**:
   - Judge **`应修改`** not only on obvious hollow packaging (empty symmetrical contrasts, mechanical triple-parallelism, empty sublimations, fake conversational tags), **but also on calm-toned disguised problems**:
     - **Zero-Information Deletion Test**: deleting the sentence loses zero facts, numbers, conditions, citations, or logical steps (merely mild academic filler or synonymous restatement of an adjacent sentence);
     - **Cross-Section Design-to-Claim Conflict**: check `global_boundary_anchors` (10–20 paragraphs away) — if an observational/cross-sectional/single-season/local-sample study issues an unconditional clinical/policy prescription or causal claim exceeding its declared scope, judge **`应修改`** even when the phrasing sounds calm and academic, and cite the conflicting paragraph anchor (e.g., `P4`, `P12`) in `context_link`.
4. **Gate 4 — Long-Range Cross-Section Verification**:
   - Never judge from the highlighted phrase alone. Cross-reference `global_boundary_anchors` and `document_outline` across **Introduction / Claims / Methods / Results / Discussion / Limitations / Ethics**.

### Step 4: Enforce Strict Output Boundaries
For each candidate ID (1-to-1 matching the extracted list):
- `candidate_id`: exact ID (e.g. `C01-1`, `C01-8`, `P01-1`).
- `observed_features`: plain-language description of what surface pattern appears (do not merely repeat checklist code names).
- `verdict`: **strictly binary** — `"应修改"` or `"应保留"`.
- `contextual_function`: the actual discourse/epistemic role in this manuscript, explicitly naming the concrete subject/topic and whether it carries substantive academic function or is hollow packaging/inflation. For `应修改` items, explicitly state **which prior section/paragraph (`P#`) it restates without new info** OR **which concrete constraint in `global_boundary_anchors` (`P#`/`T#`) it violates**.
- `traceable_evidence`: `location` (section/paragraph/table/comment ref), `quote` (**verbatim substring copied from the extracted source text**), and `context_link` (specific `P#`/`T#` anchor and cross-section linkage). Never substitute rule definitions for source quotes.
- `handling_direction`: concise editing guidance ONLY.
  - **NEVER write a rewritten version** (`禁止输出改写稿/替换稿/建议改为：……`).
  - **Entity-Anchored Preservation (NO vague placeholders like "保留核心论题")**:
    - For **`应修改`**, NEVER mark the sentence's core research subject/topic as `clean_only` (avoid "delete whole sentence" without retaining its valid topic). `boundary_protection.must_preserve` MUST explicitly name **all three**: (1) the concrete research object/topic phrase present in this sentence, (2) the concrete sample, design, measurement, time-window, or exclusion boundaries inherited from `global_boundary_anchors` (`P#`/`T#`), and (3) any adjacent structural work-scope or multi-part enumeration in `context.before` / `context.after` (keep the full multi-part scope intact rather than citing only one sub-item).
    - For **`应保留`**, `boundary_protection.protected_function` MUST explicitly enumerate **every quantitative number/range, unit, named target group/subgroup/taxon, exclusion threshold, and inference boundary** present in the sentence — omitting even one concrete qualifier causes partial boundary gaps.

### Step 5: Emit `/app/output/result.json`
Write `/app/output/result.json` conforming to [references/output-schema.json](references/output-schema.json):
- Required top-level keys: `case_id`, `result`, `evidence`, `status`, `uncertainties`.
- If `/input/case.json` defines `output_contract.required_fields` (or similar keys), ensure every required field is present at the expected level without overwriting `result.candidates`.
- Record input SHA-256, extractor version, model/seed/config notes, and per-candidate traceability index inside `evidence`.

### Step 6: Run Deterministic Output Validation
Validate the final `result.json` before finishing (use `/skills/weekly-skill/scripts/validate_judgment_output.py` in Harbor or the relative `skills/weekly-skill/scripts/validate_judgment_output.py` locally):

```bash
python3 /skills/weekly-skill/scripts/validate_judgment_output.py \
  --output /app/output/result.json \
  --extracted /app/work/extracted_candidates.json \
  --input-json /input/case.json
```

If exit code is non-zero, fix every reported violation and re-run until validation passes cleanly (`exit 0`).

---

## 2. Status Machine & Exception Handling

| `status` | Trigger Condition | Required Action |
| --- | --- | --- |
| `成功` | `.docx` parsed cleanly, all extracted candidates judged, validator exits `0` | Emit complete `result.json`; note any minor observations (e.g. SHA mismatch warning) in `uncertainties` |
| `部分完成` | `.docx` parsed partially or some candidates lack sufficient context/anchors | Judge verifiable candidates accurately; list unresolvable IDs & exact gaps in `uncertainties`; never guess |
| `无法判断` | Input `.docx` contains zero highlighted/anchored candidates or ambiguous mapping | Do NOT invent candidates; explain extraction findings in `evidence` and `uncertainties` |
| `失败` | Target `.docx` missing, unreadable/corrupted ZIP/XML, or fatal schema failure | Report exact file path and error in `status` + `uncertainties`; do NOT fabricate manuscript content |

---

## 3. Resource Index
- [README.md](README.md) — Loading instructions, dependencies, reproducibility (M01/M02), and self-check protocol.
- [references/decision-framework.md](references/decision-framework.md) — Contextual criteria, protected academic functions, severe misjudgment redlines, and domain examples.
- [references/output-schema.json](references/output-schema.json) — JSON Schema for `/app/output/result.json`.
- [references/config-schema.json](references/config-schema.json) — Configurable options (`genre`, `language`, `author_scope`, `locked_ranges`, `context_window`).
- [scripts/extract_docx_candidates.py](scripts/extract_docx_candidates.py) — Zero-dependency `.docx` OpenXML candidate & context extractor.
- [scripts/validate_judgment_output.py](scripts/validate_judgment_output.py) — Zero-dependency 7-point output validator.
- [examples/m02_synthetic_run_record.json](examples/m02_synthetic_run_record.json) & [examples/m02_walkthrough.md](examples/m02_walkthrough.md) — M02 reproducible synthetic run record.
