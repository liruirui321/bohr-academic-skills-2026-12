---
name: results-and-discussion-writing
version: 2.2.0
description: >-
  Bilingual (CN+EN) Results and Discussion writing skill (challenge-caca73b2, Writing 10).
  Extracts experimental tables, figures, captions, stats, and citations; enforces strict
  Results vs Discussion separation, numeric parity (±, %, P, CI, n), null-finding survival,
  calibrated causal boundaries, concrete limitations, and symmetric /app/output/result.json.
---

# Results & Discussion Writing (`challenge-caca73b2`, Writing 10)

Transform experimental tables, figure captions, stats, and references into **submission-ready, domain-rich Results and Discussion prose** (`结果与讨论`), guaranteeing numeric parity, strict section separation, calibrated inference, and verifiable provenance.

> **Four Core Pillars / 四大核心原则**
> 1. **读得准**: Verify every value, unit, `SD`/`SEM`/`95% CI`/`IQR` error bar, panel label (`Fig. 1A–D`), `n`, and `P`-value from inputs—never guess unreadable points or unlabeled error bars.
> 2. **分得清**: **Results** reports observations, `n`, error bars, `P`-values, and null/subgroup limits **only** (zero speculation or literature comparison). **Discussion** synthesizes findings, compares grounded citations, frames hedged mechanisms (`"may reflect"`), and states concrete limitations.
> 3. **说得住**: Hedge trends (`"numerically higher, P = 0.084, not statistically significant"`), retain null findings (`P >= 0.05`), and never overclaim causality on observational data.
> 4. **核得了**: Anchor claims in `evidence_map[]`; log missing error bars or unreadable files in `uncertainties[]`.

---

## 4-Step Execution Workflow

### Step 1 — Extract Verified Data, Table Parity & Gaps (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_data_and_figures.py \
  --out /app/work/extracted_data.json --md-out /app/work/extracted_data.md
```
Inspect `/app/work/extracted_data.json`: `csv_summaries[]` (`count`, `mean`, `sd`, `sem`, `median`, `min`, `max`), `stat_anchors` (`raw_numbers`, `pm_intervals`, `ci_intervals`, `table_row_counts`, `significant_p`, `non_significant_p`, `error_bar_types`, `figure_table_labels`, `dois`, `citations`), `observational_or_correlational`, and `data_gaps[]`.

### Step 2 — Author Genuine Results & Discussion Prose
Follow [results-discussion-playbook.md](references/results-discussion-playbook.md) and **author complete, natural scholarly prose directly from extracted tables/figures** into `/app/work/results_section.md`, `/app/work/discussion_section.md`, and `/app/work/rd_meta.json` (`evidence_map`, `change_log`, `uncertainties`). Strip placeholders/meta labels (`TODO`, `TBD`, `[Results]`, `Draft Note:`).

| Section | Must Include | Strictly Forbidden |
| --- | --- | --- |
| **Results** | Figure/table order, units & `n`, error bars, `P < 0.05` & null `P >= 0.05`, subgroup limits | Literature comparisons, mechanism speculation, ungrounded digits |
| **Discussion** | Synthesis, grounded DOI/citation comparisons, hedged mechanisms, concrete limitations, future scope | Fabricated stats, causal overclaims on observational data, boilerplate |

### Step 3 — Package Symmetric `/app/output/result.json` (`< 1s`)
Use `build_rd_output.py` (or `extract_data_and_figures.py --emit-result`) strictly as a JSON contract packager for your authored prose (zero extra sidecars, no copied path-spec keys):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_rd_output.py --out-dir /app/output
```
Verify `conservation_diff`: `ungrounded_stat_claims == []`, `null_outcomes_preserved == true`, `results_discussion_bleed == null`, `causal_overclaim_detected == false`, `unverified_dois == []`, `unverified_citations == []`.

### Step 4 — Run Non-Deadlocking Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_results_discussion.py \
  --out-dir /app/output --report /app/work/validation_report.json
```
- **Exit `1` (`critical_errors`)**: missing/invalid `result.json`, empty deliverable, `case_id` mismatch, unexpected or copied path-spec keys, extra sidecars, missing contract path, or placeholders. Fix immediately.
- **Exit `0` (`warnings`)**: section bleed, numeric drift, hidden null, causal overclaim, unverified citations, generic limitations, or unflagged `data_gaps`. Refine once without looping.

---

## Status Contract & References

| `status.code` | Condition | Action |
| --- | --- | --- |
| `success` | All tables/figures grounded, Results/Discussion separated, zero `data_gaps` | Emit `result.json` (`uncertainties: []`) + prose |
| `partial` | Unlabeled error bars, unreadable/image-only file, or missing refs | Deliver grounded prose; log gaps in `uncertainties[]` |
| `unable_to_determine` / `refused` / `failed` | No data / asked to falsify / corrupted file | Report boundary or error honestly |

- References: [results-discussion-playbook.md](references/results-discussion-playbook.md) · [config-schema.json](references/config-schema.json) · [output-schema.json](references/output-schema.json) · [synthetic_walkthrough.md](examples/synthetic_walkthrough.md).
