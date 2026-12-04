---
name: results-and-discussion-writing
version: 2.0.0
description: >-
  Bilingual (CN+EN) Results and Discussion writing skill (challenge-caca73b2, Writing 10).
  Auto-discovers experimental tables, figures, captions, and stats outputs; computes exact
  group/column summaries and numeric/P-value/hedge conservation diffs; enforces Results vs
  Discussion separation, null-finding survival, and causal boundaries; dynamically honors
  output_contract into /app/output/result.json without blocking validator deadlocks.
---

# Results & Discussion Section Writing / 结果与讨论章节写作 (`challenge-caca73b2`)

Transform experimental tables, figure captions, statistical outputs, and reference records into **submission-ready Results and Discussion sections** (`结果与讨论`), guaranteeing numerical fidelity, strict section separation, calibrated inference, and verifiable provenance.

> **Four Core Pillars / 四大核心原则**
> 1. **读得准 (Exact Reading)**: Verify every value, unit, `SD`/`SEM`/`95% CI`/`IQR` error-bar definition, multi-panel label (`Fig. 1A–D`), and `P`-value directly from extracted tables/captions—never guess unreadable chart points or unlabeled error bars.
> 2. **分得清 (Section Separation)**:
>    - **Results (结果段)**: Observed phenomena, direction, magnitude, `n`, error bars, exact `P`-values, and null/negative/subgroup boundaries **ONLY**. Zero mechanism speculation or prior literature comparison.
>    - **Discussion (讨论段)**: Key synthesis (no raw number dump), explicit comparison with consistent & inconsistent prior literature, explicitly hedged mechanistic hypotheses (`"may reflect"`, `"推测可能"`), causal boundaries, and concrete limitations.
> 3. **说得住 (Calibrated Strength)**: Preserve non-significant trends (`"numerically higher, P = 0.084, not statistically significant"`), dose/subgroup limits, and correlation vs. causation; never hide null outcomes (`P >= 0.05`).
> 4. **核得了 (Full Traceability)**: Anchor every numeric claim to `Fig. N`, `Table N`, or a stats/CSV file in `evidence_map`; flag any missing data or unlabeled error bars in `uncertainties`.

---

## Fast 4-Step Execution Workflow / 四步高效工作流

### Step 1 — Pre-Extract Verified Data, Captions & Gaps (`< 1s`)
Run the auto-discovering extractor (automatically checks `/input`, `/app/input`, `./input`, or `cwd`, and handles missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_data_and_figures.py \
  --out /app/work/extracted_data.json \
  --md-out /app/work/extracted_data.md
```
Inspect `/app/work/extracted_data.json`:
- `csv_summaries[]`: exact computed `count`, `mean`, `sd`, `sem`, `median`, `min`, `max` (overall + per-group).
- `stat_anchors`: `raw_numbers`, `significant_p` (`P < 0.05`), `non_significant_p` (`P >= 0.05`), `error_bar_types`, `figure_table_labels`, `dois`.
- `data_gaps[]`: `unspecified_error_bar`, `image_only_figure`, or missing `case.json`. Visually inspect any image-only figures if readable; record unreadable values in `uncertainties[]`.

---

### Step 2 — Draft Results & Discussion (`results_section.md`, `discussion_section.md`)
Follow [results-discussion-playbook.md](references/results-discussion-playbook.md) and write `/app/work/results_section.md`, `/app/work/discussion_section.md`, and `/app/work/rd_meta.json`:

| Section / 章节 | Must Include / 必须包含 | Strictly Forbidden / 严格禁止 |
| --- | --- | --- |
| **Results (结果段)** | Figure/table order, exact units & `n`, error-bar definition, both `P < 0.05` and **null/non-significant** outcomes (`P >= 0.05`), subgroup/dose boundaries | Literature comparisons (`consistent with prior studies`), mechanistic speculation (`may be due to...`), invented precision |
| **Discussion (讨论段)** | 1) Concise synthesis; 2) Agreement & disagreement with cited DOIs; 3) Hedged mechanism hypotheses; 4) Concrete limitations (design, sample, assay, attrition, follow-up) | Copying raw tables verbatim, causal overclaims (`proves causation`) on observational data, generic boilerplate-only limitations |

`/app/work/rd_meta.json` structure:
```json
{
  "evidence_map": [{"claim_id": "RD-01", "material_id": "<rel_path>", "locator": "Fig. 1A / Table 1", "support_status": "verified"}],
  "change_log": [{"location": "Results", "action": "preserved_null", "reason": "Reported P >= 0.05 subgroup without suppression"}],
  "uncertainties": []
}
```

---

### Step 3 — Assemble `/app/output/result.json` & Conservation Diff (`< 1s`)
Run the builder to write `/app/output/result.json`, `/app/output/results_and_discussion.md`, dynamically honor **every** field/path in `case.json`'s `output_contract`, and compute deterministic `conservation_diff`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_rd_output.py \
  --out-dir /app/output
```
Check the emitted `conservation_diff` inside `/app/output/result.json`:
- `ungrounded_stat_claims`: verify any flagged numbers aren't typos or invented digits.
- `null_outcomes_preserved`: must be `true` when `has_null_or_nonsig_outcomes` is true.
- `results_discussion_bleed` & `causal_overclaim_detected`: should be `null` / `false`.

---

### Step 4 — Run Non-Deadlocking Diagnostic Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_results_discussion.py \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
- `critical_errors` (causes `exit 1`): missing/invalid `/app/output/result.json`, empty deliverable, `case_id` mismatch, missing required `output_contract` path file, or `TODO`/`TBD`/`FIXME` placeholders. Fix immediately if non-empty.
- `warnings` (advisory only, `exit 0`): section bleed, ungrounded numbers, hidden null findings, causal overclaims, missing concrete limitations, or unflagged `data_gaps`. Address any genuine issues once without entering a blocking retry loop.

---

## Status Machine & Failure Handling / 状态机与异常处理

| `status.code` | Condition | Required Action |
| --- | --- | --- |
| `success` | All tables/figures grounded, Results/Discussion cleanly separated, zero `data_gaps` | Write complete `/app/output/result.json` + `.md` |
| `partial` | Unlabeled error bars (`SD`/`SEM` missing), image-only figure lacking numeric table, or missing ref/caption | Deliver grounded parts honestly; set `status.code="partial"` and list gaps in `uncertainties[]` |
| `unable_to_determine` | No experimental data, tables, figures, or captions supplied | Do NOT invent numbers or prose; explain exact missing inputs |
| `refused` | Asked to suppress null/negative results, alter `P`-values, or fabricate statistics | Refuse clearly and state academic integrity reason |
| `failed` | Input files corrupted/unreadable | Report exact file path and read error |

## Output Contract & Key Constraints / 输出契约与关键边界
- **Required Output File**: `/app/output/result.json` (plus `/app/output/results_and_discussion.md` or any path field specified in `case.json`'s `output_contract`).
- **Dynamic Contract Compliance**: `build_rd_output.py` automatically preserves `case_id` and populates every key listed in `output_contract` (`deliverable`, `result`, `preserved_facts`, `evidence_map`/`evidence`, `change_log`, `status`, `uncertainties`, and custom keys).
- **Never fabricate** missing numbers, `SD`/`SEM` definitions, `P`-values, sample sizes (`n`), or DOIs.
- **Keep Results observational and Discussion interpretive**; always retain negative/null results (`P >= 0.05`) and state concrete study limitations (design, sample, measurement, statistical power).
- **Zero Validator Deadlock**: If `/app/output/result.json` exists, has valid JSON, matches `case_id`, contains non-empty content, and has zero placeholders, `validate_results_discussion.py` exits `0` while reporting any style/fidelity diagnostics in `warnings`.

## Reference Files / 参考资源
- Playbook & phrasing boundaries: [results-discussion-playbook.md](references/results-discussion-playbook.md)
- Output & config schemas: [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json)
- Synthetic walkthrough: [synthetic_walkthrough.md](examples/synthetic_walkthrough.md), [synthetic_result_sample.json](examples/synthetic_result_sample.json)

