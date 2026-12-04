---
name: results-and-discussion-writing
version: 1.0.0
description: >-
  Data-accurate Results and Discussion writing skill (challenge-caca73b2, Writing 10).
  Computes verified table summaries, audits figure/table captions, error-bar types,
  and statistical outputs, strictly separates observational Results from interpretive
  Discussion, enforces null-result survival, causal boundary discipline, and specific
  limitations, and validates deliverables under output-contract.
---

# Results & Discussion Section Writing (`challenge-caca73b2`, Writing 10)

Transform experimental tables, figures, captions, statistical outputs, and reference records into **submission-ready Results and Discussion sections** with strict numerical fidelity, clean section separation, calibrated inference, and verifiable provenance.

> **Four Core Pillars**:
> 1. **读得准 (Exact Reading)**: Verify every value, unit, error-bar definition (`SD`/`SEM`/`95% CI`/`IQR`), multi-panel label (`Fig. 1A–D`), and `P`-value directly from tables/captions/stats outputs—never guess unreadable chart axes or unlabeled error bars.
> 2. **分得清 (Strict Section Separation)**:
>    - **Results**: Report observed phenomena, direction, magnitude, significance, and negative/null/subgroup boundaries ONLY—zero mechanism speculation or literature comparison.
>    - **Discussion**: Interpret findings, compare explicitly with consistent and inconsistent prior literature, explicitly mark mechanistic hypotheses as speculation, and state concrete method/sample/measurement limitations.
> 3. **说得住 (Calibrated Strength)**: Distinguish `"trending but non-significant"` (`P >= 0.05`), dose/subgroup-restricted effects, and correlation vs. causation; never turn null findings positive or small fluctuations into broad conclusions.
> 4. **核得了 (Full Traceability)**: Every numeric claim points to `Fig. N`, `Table N`, or a stats/CSV file in `evidence_map`; every discussion reference maps to an indexed citation.

---

## 1. Execution Pipeline (5 Steps)

### Step 1 — Extract Verified Statistics, Captions & Gaps
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_data_and_figures.py \
  --input-dir /input \
  --out /app/work/extracted_data.json \
  --md-out /app/work/extracted_data.md
```
Inspect `/app/work/extracted_data.json`:
- `csv_summaries[]`: exact computed `count`, `mean`, `sd`, `min`, `max` for numeric columns in `.csv`/`.tsv` tables.
- `stat_anchors`: extracted numbers+units, `significant_p` (`P < 0.05`), `non_significant_p` (`P >= 0.05` / `ns`), `error_bar_types`, and `figure_table_labels`.
- `data_gaps`: missing figures/tables, `unspecified_error_bar`, or image-only figures lacking raw numeric tables. (If image-only figures exist, inspect the image directly or report exact unreadable values in `uncertainties`—never guess!).

### Step 2 — Plan Results & Discussion Structure ([Playbook](references/results-discussion-playbook.md))
- **Results**: Organize by figure/table sequence or research question; report primary positive, secondary, and **null/negative** outcomes faithfully with exact units, `n`, error bars, and `P`-values.
- **Discussion**:
  1. Concise synthesis of key findings (no raw data repetition dump);
  2. Literature comparison (explicitly noting agreement, disagreement, and methodological reasons);
  3. Mechanistic interpretation explicitly hedged (`"may reflect"`, `"we hypothesize"`, `"推测可能"`);
  4. Causal boundary & concrete Limitations (sample, design, measurement, statistical power/missingness—not generic boilerplate).

### Step 3 — Draft Sections & Metadata
Save `/app/work/results_section.md`, `/app/work/discussion_section.md` (or combined `/app/work/draft_rd.md`), and `/app/work/rd_meta.json` (`evidence_map`, `preserved_facts`, `change_log`, `uncertainties`).

### Step 4 — Assemble Output Contract Deliverables
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_rd_output.py \
  --case-json /input/case.json \
  --extracted /app/work/extracted_data.json \
  --results-md /app/work/results_section.md \
  --discussion-md /app/work/discussion_section.md \
  --meta /app/work/rd_meta.json \
  --out-dir /app/output
```

### Step 5 — Run 10-Point Results & Discussion Fidelity Validator
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_results_discussion.py \
  --case-json /input/case.json \
  --extracted /app/work/extracted_data.json \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```
Fix any errors (Results/Discussion bleed, invented number/error-bar type, hidden null finding, causal escalation, generic-only limitation, or unflagged `data_gaps`) until `exit 0`.

---

## 2. Status Machine

| `status.code` | Condition | Action |
| --- | --- | --- |
| `success` | All required tables/figures grounded, Results/Discussion cleanly separated, validator `exit 0` | Emit complete `result.json` + editable `.md` |
| `partial` | Unlabeled error bars, image-only figure without numeric table, or missing reference/caption | Deliver grounded parts cleanly; flag gaps in `uncertainties` |
| `unable_to_determine` | No experimental data/tables/figures supplied | Do NOT invent results; explain missing inputs |
| `refused` | Asked to hide null results, alter `P`-values, or fabricate data | Refuse clearly |
| `failed` | Input files corrupted/unreadable | Report exact file and error |
