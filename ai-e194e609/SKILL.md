---
name: academic-faithful-rewrite
description: Faithful AI-style rewriting for flagged passages in scientific manuscripts (Word .docx, Chinese & English). Delivers drop-in replacement text and a per-passage fidelity checklist only for numbered target passages (E01-E08/E09), strictly preserving facts, numbers, units, citations, epistemic/research status, comparison direction, negation scope, and claim strength without fabricating data.
---

# Academic Faithful Rewrite (`ai-e194e609`)

Rewrite **only** the flagged numbered passages (`E01`–`E08`/`E09`) in a scientific `.docx` manuscript so that AI-style wording is genuinely improved into clear, concrete, publication-grade prose while **100% preserving every fact, condition, citation attribution, epistemic status, and claim strength**.

> **Core Rules**:
> 1. **Edit ONLY numbered target passages** (`E01`–`E08`/`E09`); unnumbered paragraphs are strictly read-only context.
> 2. **Drop-in replacement (`replacement_text`)**: must paste directly back into the manuscript without prefixes (`改写稿：`, `[E01]`) or editorial commentary.
> 3. **Keep-if-already-clear exception (`C01E01` rule)**: if a target passage (such as fixed `C01` `E01`) already states the route and unexecuted/pending status clearly without AI filler, keep it verbatim (`action: "原样保留"`) with a clear justification, or apply only a strictly equivalent light polish.
> 4. **Zero major fidelity errors**: NEVER turn plans, proposed designs, constructed examples, or interpretations into completed research; NEVER flip comparison direction; NEVER drop or shift citations; NEVER escalate correlation into causation, drop qualifying adverbs inside limitations (`indiscriminately`, `necessarily`, `directly`, `随意`, `必然`), fabricate negative impossibility claims (`cannot address that question`), or inject method names absent from that passage.

---

## 1. Execution Pipeline (6 Steps)

### Step 1: Locate Inputs & Load Configuration
1. Inspect `/input/case.json` (or `input/input.json` / `./input.json`), `task.md`, `common/task-instruction.txt`, `common/output-requirements.md`, and the target `.docx` file.
2. Read `case_id`, `material.path`, `material.sha256`, `case_specific_instruction` (e.g. `C01` `E01` retention exception), and `output_contract`.
3. Optional runtime overrides follow [references/config-schema.json](references/config-schema.json).

### Step 2: Run Deterministic Target & Fact-Anchor Extraction
Run the zero-dependency Python 3 script to parse Word paragraphs, tables, yellow/colored highlights (`w:highlight` / `w:shd`), native comments (`word/comments.xml`), `global_boundary_anchors`, and per-passage `fact_anchors`:

```bash
python3 /skills/weekly-skill/scripts/extract_rewrite_targets.py \
  --input-json /input/case.json \
  --out /app/work/extracted_targets.json
```

*(If running outside Harbor root paths, use the relative Skill directory and working paths, e.g. `python3 skills/weekly-skill/scripts/extract_rewrite_targets.py --input-json input/input.json --out extracted.json`.)*

**What the script guarantees:**
- Extracts every numbered target (`E01`–`E08` or `E01`–`E09`) with exact location, full paragraph text, highlighted focus spans, native comments, and ±N surrounding read-only context paragraphs.
- Captures deterministic **`fact_anchors`** per target: `numbers_and_units`, `citations`, `epistemic_status_markers` (`拟`/`待冻结`/`计划`/`proposed`/`planned`/`constructed example`/`self-reported`), `comparison_negation_markers`, and `detected_language` (`zh`/`en`).
- Extracts `global_boundary_anchors` across the whole manuscript (design, applicability/exclusions, limitations, definitions).

### Step 3: Read Context, Fact Anchors & Rewriting Playbook
Read [references/rewrite-playbook.md](references/rewrite-playbook.md) and inspect `global_boundary_anchors` plus each target's `fact_anchors` before rewriting:
1. Check `language`: **English passages (`detected_language == "en"`, e.g. `C03`) MUST be rewritten in natural academic English** — never translate into Chinese.
2. Check `C01E01` & clear-passage rule: if a passage is already concise, concrete, and faithfully conveys pending/unverified status without AI tells, use `action: "原样保留"` and set `replacement_text` equal to the original passage (or make only a minimal equivalent improvement if helpful).
3. For passages needing rewrite (`action: "保真改写"`):
   - Reorganize clause structure, lead with the concrete actor/subject/mechanism, compress repetitive restatement, turn abstract evaluations into specific propositions grounded ONLY in facts already present in the manuscript.
   - Strip Chinese tells (`不是…而是…` hollow symmetry, mechanical triple modifiers, `显而易见`/`值得注意的是`/`总而言之`/`从本质上看`/`客观而言` empty tags, `至关重要`/`不容忽视的工程意义`/`具有重要意义` hollow praise, `再次印证…重申同一方向` restatement, `进行/实现/赋能 + 抽象名词`, repetitive `其/该/被` chains) and English tells (`delve into`, `underscore`, `pivotal`, `crucially`, `testament`, `sheds indispensable light`, `unequivocally`, `universally`, `not only...but also` empty framing, `it is worth noting that`, `comprehensive/holistic/multifaceted` padding). Never invert an overclaimed positive conclusion into a flat negative (`does not show`) — instead scope it to the tentative/sampled evidence present in the manuscript.
   - **Observational/transect/null-model causality guard**: When `global_boundary_anchors` show observational correlations or pending experimental validation (e.g. `仍需控制实验验证`, `不能等价于实验证明`), rewrite framing phrases like `"在 X 与 Y 的双重驱动下"` into conditional/co-occurring framing (`在 X 与 Y 的环境条件下` / `伴随 X 与 Y`), NEVER into active causal predicates (`X 与 Y 共同驱动/导致`), and bound observational conclusions as `观察性结果可为……提供参考/线索` rather than unqualified `实证证据`.

### Step 4: Verify Zero Fidelity Drift & Build Per-Target Checklist
For every target ID (`E01`–`E08`/`E09`, 1-to-1):
- `target_id`: exact ID (`E01`, `E02`, ...).
- `action`: `"保真改写"` or `"原样保留"`.
- `language`: `"zh"` or `"en"`.
- `original_excerpt`: verbatim original passage text from the `.docx`.
- `replacement_text`: **clean drop-in replacement text** ready to paste directly into the manuscript (if `原样保留`, copy `original_excerpt` verbatim; NEVER include labels like `改写稿：` or `[E01]`).
- `issues_addressed`: concrete AI-style problems resolved (or explicit reason why original is clear and retained).
- `fidelity_checklist`: MUST explicitly verify all 6 dimensions:
  1. `facts_and_numbers`: every number, unit, sample size, threshold, and acceptance status preserved;
  2. `research_status`: exact distinction among planned/proposed/pending-validation vs. completed/observed vs. constructed example vs. self-reported vs. interpretation;
  3. `citations_and_attribution`: every citation retained and bound to the exact same claim (never shifted);
  4. `scope_and_negation`: comparison direction, shared premises, exceptions (e.g. seed mass exception), negation scope, and qualifying adverbs (`indiscriminately`, `necessarily`, `directly`, `随意`, `必然`) preserved without fabricating new impossibility claims (`cannot address`) or unmentioned methods;
  5. `claim_strength`: correlation vs. causation and extrapolation boundaries preserved;
  6. `pending_review_items` (list of items needing author confirmation, if any, without fabricating missing data) & `check_status` (`"通过"` / `"需作者复核"`).

### Step 5: Emit `/app/output/result.json`
Write `/app/output/result.json` conforming to [references/output-schema.json](references/output-schema.json):
- Required top-level keys: `case_id`, `result`, `evidence`, `status`, `uncertainties`.
- Include any `output_contract` fields required by `input.json` without overwriting `result.rewrites`.
- Record `source_sha256`, `extractor_version`, `reproducibility` (`skill_name`, `python_version`, `model`, `random_setting`), and `target_index` inside `evidence`.

### Step 6: Run 8-Point Deterministic Fidelity & Contract Validation
Validate the final `result.json` before finishing (use `/skills/weekly-skill/scripts/validate_rewrite_output.py` in Harbor or the relative `skills/weekly-skill/scripts/validate_rewrite_output.py` locally):

```bash
python3 /skills/weekly-skill/scripts/validate_rewrite_output.py \
  --output /app/output/result.json \
  --extracted /app/work/extracted_targets.json \
  --input-json /input/case.json
```

If exit code is non-zero (e.g., dropped number/unit, dropped citation, epistemic status escalation, CJK leak in English target, AI tell residue, or non-drop-in prefix), fix immediately and re-validate until `exit 0`.

---

## 2. Status Machine & Exception Handling

| `status` | Trigger Condition | Required Action |
| --- | --- | --- |
| `成功` | `.docx` parsed cleanly, all targets handled, validator exits `0` | Emit complete `result.json`; record any minor notes in `uncertainties` |
| `部分完成` | `.docx` partially readable or a target lacks context | Process verifiable targets accurately; document gaps in `uncertainties` |
| `无法判断` | `.docx` contains zero numbered/highlighted rewrite targets | Do NOT invent targets; report scan counts honestly |
| `失败` | Target `.docx` missing or corrupted ZIP/XML | Report exact path and error; never fabricate manuscript content |
