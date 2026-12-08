---
name: results-and-discussion-writing
version: 2.1.0
description: >-
  Bilingual (CN+EN) Results and Discussion writing skill (challenge-caca73b2).
  Extracts tables, captions, stats, and citations; enforces strict Results vs
  Discussion separation, cross-table/prose numeric parity, null-finding
  survival, calibrated causal boundaries, and grounded citations into
  /app/output/result.json without blocking validator deadlocks.
---

# Results & Discussion Writing (`challenge-caca73b2`)

Produce **submission-ready Results and Discussion sections** (`结果与讨论`) from experimental tables, captions, statistical outputs, and reference records with exact numeric parity, strict section separation, and verifiable provenance.

## Four Core Pillars
1. **Exact Reading (读得准)**: Read every value, unit, `SD`/`SEM`/`95% CI`/`IQR` error-bar definition, panel label (`Fig. 1A–D`), and `P`-value from extracted inputs. Never guess unread points or unlabeled error bars.
2. **Strict Section Separation (分得清)**:
   - **Results (结果段)**: Objective observations, summary stats (`mean ± SD`, `n`, `P`), and test outcomes (including null `P >= 0.05` and subgroup limits) **only**. Zero mechanistic speculation or literature comparisons.
   - **Discussion (讨论段)**: Calibrated mechanistic interpretation (hedged), consistent & inconsistent prior literature comparisons, concrete limitations, and future scope. Zero fabricated stats.
3. **Calibrated Inference (说得住)**: Keep non-significant trends hedged (`"numerically higher, P = 0.084, not statistically significant"`). Never make causal overclaims on observational/correlational designs.
4. **Full Traceability (核得了)**: Anchor numeric claims and citations to inputs in `evidence_map`; flag missing error bars, unreadable files, or gaps in `uncertainties`.

## 4-Step Execution Workflow

### Step 1 — Extract Verified Data, Citations & Gaps (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_data_and_figures.py \
  --out /app/work/extracted_data.json --md-out /app/work/extracted_data.md
```
Inspect `/app/work/extracted_data.json`:
- `csv_summaries[]`: `count`, `mean`, `sd`, `sem`, `median`, `min`, `max` (overall + per-group).
- `stat_anchors`: `raw_numbers`, `significant_p`, `non_significant_p`, `error_bar_types`, `figure_table_labels`, `dois`, `citations`.
- `observational_or_correlational` & `data_gaps[]`: `unspecified_error_bar`, `image_only_figure`, `unreadable_or_empty`.

### Step 2 — Draft Clean Sections & Provenance Metadata
Follow [results-discussion-playbook.md](references/results-discussion-playbook.md) and write `/app/work/results_section.md`, `/app/work/discussion_section.md`, and `/app/work/rd_meta.json` (`evidence_map`, `change_log`, `uncertainties`). Strip all placeholders/meta labels (`TODO`, `TBD`, `[Results]`, `Draft Note:`).

| Section | Must Include | Strictly Forbidden |
| --- | --- | --- |
| **Results** | Figure/table order, exact units & `n`, error-bar type, `P < 0.05` and null `P >= 0.05`, subgroup limits | Literature comparisons, mechanism speculation, ungrounded digits |
| **Discussion** | Synthesis, grounded DOI/citation comparisons, hedged mechanisms (`may reflect`), concrete limitations, future scope | Fabricated stats, causal overclaims on observational data, generic boilerplate |

### Step 3 — Build `/app/output/result.json` & Conservation Diff (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_rd_output.py \
  --out-dir /app/output
```
Verify `conservation_diff`: `ungrounded_stat_claims == []`, `null_outcomes_preserved == true`, `results_discussion_bleed == null`, `causal_overclaim_detected == false`, `unverified_dois == []`, `unverified_citations == []`.

### Step 4 — Run Non-Deadlocking Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_results_discussion.py \
  --out-dir /app/output --report /app/work/validation_report.json
```
- **Exit `1` (`critical_errors`)**: missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing required `output_contract` path, or placeholders (`TODO`/`TBD`/`FIXME`). Fix immediately.
- **Exit `0` (`warnings`)**: advisory diagnostics (section bleed, numeric drift, hidden null, causal overclaim, unverified citations, generic limitations, unflagged `data_gaps`). Fix genuine issues once without retry loops.

## Status Machine & Output Contract
- **Required Output**: `/app/output/result.json` + `/app/output/results_and_discussion.md` (zero unrequested sidecars).
- `success`: all tables/figures grounded, Results/Discussion separated, zero `data_gaps`.
- `partial`: unlabeled error bars, unreadable/image-only input, or missing refs listed in `uncertainties[]`.
- `unable_to_determine` / `refused` / `failed`: no readable data / asked to falsify / corrupted files.
- Dynamic `output_contract` fields and `case_id` are auto-populated (see [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json)).
- Walkthrough: [synthetic_walkthrough.md](examples/synthetic_walkthrough.md), [synthetic_result_sample.json](examples/synthetic_result_sample.json).
