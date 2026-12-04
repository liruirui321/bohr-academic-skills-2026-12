---
name: research-frontier-trend-analyzer
version: 2.0.0
description: >-
  Source-bound research frontier, inflection point, terminology drift, and emerging-gap
  detection skill (challenge-073af7d3, V2). Auto-discovers /input or workspace corpora
  (JSON/CSV/TSV/BibTeX), deduplicates records, separates real inflections from small-N
  (<5) noise, ranks multi-criteria representative works, verifies gaps via exclusion
  matrices, and packages /app/output/result.json honoring live output_contract.
---

# 研究前沿与趋势分析 | Research Frontier & Trend Analyzer (`challenge-073af7d3` V2)

Follow this **4-step deterministic pipeline** to analyze temporal literature corpora and write **`/app/output/result.json`**, preserving `case_id` and dynamically honoring every field in the live `output_contract`.

> **Core Integrity Rules / 核心底线 (去重算准 · 区分拐点 · 识别漂移 · 空白有据)**:
> 1. **去重与年份阶段溯源 (Exact Deduplication & Date-Stage Provenance)**: Deduplicate by DOI/PMID/normalized title+year, preserve `unknown_year` counts explicitly, and distinguish `published_print`, `online_first`, and `preprint`.
> 2. **拐点 vs 小样本噪声 (Inflections vs. Small-N Noise)**: Never call an annual count `N < 5` a `sustained_inflection`—classify `N < 5` as `small_sample_fluctuation` and warn transparently.
> 3. **演进 vs 术语漂移 (Topic Evolution vs. Terminology Drift)**: Separate conceptual `emerging`/`growing`/`merging`/`splitting`/`declining` from pure `terminology_drift` (renaming without conceptual shift).
> 4. **多维选代表作 & 排除型空白 (Multi-Criteria Reps & Exclusion-Backed Gaps)**: Select representative works via composite criteria (`foundational_method`, `recent_frontier_shift`, `regime_boundary_case`), never citations alone; back every research gap with `search_scope_checked`, `exclusion_evidence`, and `supporting_record_ids[]`.

---

## Step 1 — Auto-Discover Corpus, Deduplicate & Detect Inflections/Gaps (~1s)

Run the V2 quantitative analyzer (auto-discovers `/input`, `/app/input`, `./input`; tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_research_trends.py \
  --out /app/work/trend_analysis.json \
  --md-out /app/work/trend_report.md
```
Inspect `/app/work/trend_analysis.json`:
- `case_id` & live `output_contract`;
- `corpus_summary`: `raw_record_count`, `duplicates_removed`, `deduplicated_record_count`, `unknown_year_count`, `date_stage_breakdown`;
- `temporal_trends[]`: annual counts, `topic_shares`, `yoy_growth_rate`, and `signal_classification`;
- `frontier_topics[]`, `representative_candidates[]`, and `emerging_gap_matrix[]`.

---

## Step 2 — Build Contract-Compliant Frontier Deliverable (<1s)

Run the `<1s` contract packager:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_trend_contract.py \
  --analysis-json /app/work/trend_analysis.json \
  --out-dir /app/output
```
This deterministic step constructs `temporal_trends`, `topic_evolution`, multi-criteria `representative_works`, exclusion-backed `research_gaps`, `evidence[]`, and `uncertainties[]`, and writes `/app/output/result.json` honoring live `output_contract` fields.

---

## Step 3 — Refine Topic Drift & Gap Explanations (Targeted Polish)

Inspect `/app/output/result.json` and refine where needed:
1. Check `topic_evolution[]`: distinguish true conceptual `merging`/`splitting` from `terminology_drift` using titles/abstracts in `trend_analysis.json`.
2. Check `representative_works[]`: verify selections span early foundations, recent frontier shifts, and negative/boundary studies rather than citation count alone.
3. Check `research_gaps[]`: state the exact local corpus boundary (`local_bounded_sources`)—never claim exhaustive global literature coverage.

---

## Step 4 — Non-Deadlocking Validation & Clean Termination

Run the V2 validator once after finalizing `/app/output/result.json`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_trend_output.py \
  --analysis-json /app/work/trend_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Review `warnings[]`—resolve any genuine count or gap issue in **at most one edit pass**, then terminate cleanly.
- **Exit 1 (`critical_errors` non-empty)**: Only fires for missing/invalid `result.json`, empty deliverable, `case_id` mismatch (when present), missing `output_contract` field/file, or unreplaced placeholder (`TODO`/`TBD`). Fix and re-run once.

---

## Signal Taxonomy, Contract & Status Reference

| Dimension | Allowed Enum Values | Guardrail |
| --- | --- | --- |
| `signal_classification` | `sustained_inflection`, `small_sample_fluctuation`, `steady_plateau`, `insufficient_span` | `N < 5` must warn against inflection overclaim |
| `evolution_type` | `emerging`, `growing`, `merging`, `splitting`, `declining`, `terminology_drift` | Separate naming drift from new methods |
| `selection_criterion` | `foundational_method`, `recent_frontier_shift`, `regime_boundary_case`, `benchmark_dataset`, `negative_or_failure_study`, `high_centrality_bridge` | Never rank by citations alone |

### Date-Stage Provenance & Dynamic `output_contract` / 发表阶段与契约对齐
| `date_stage` | Meaning | Handling Rule |
| --- | --- | --- |
| `published_print` | Formal paginated volume/issue | Counted in canonical annual total |
| `online_first` | Accepted online ahead of print | Record edge-year sensitivity in `uncertainties[]` |
| `preprint` | arXiv / bioRxiv / medRxiv manuscript | Never merge silently with peer-reviewed print counts |
| `unknown_year` | Missing publication year metadata | Keep in `unknown_year_record_ids[]` so sums conserve |

- Always write `/app/output/result.json` with exact `case_id` (when present) and mirror every key/file in `case.json["output_contract"]`.
- `status`: `success` (sufficient multi-year corpus, zero small-N/unknown-year caveats), `partial` (small-N `<5`, `unknown_year`, or `preprint` caveats present), `cannot_determine` / `failed` (empty or corrupted corpus).
- References: [references/trend-gap-taxonomy.json](references/trend-gap-taxonomy.json), [references/trend-analysis-playbook.md](references/trend-analysis-playbook.md), [references/output-schema.json](references/output-schema.json), [references/config-schema.json](references/config-schema.json).

---

## Fast Execution Guardrails / 高效执行约束
1. Run `analyze_research_trends.py` once to deduplicate, compute annual metrics, and detect inflections/gaps.
2. Run `build_trend_contract.py` to package `/app/output/result.json` honoring live `output_contract`.
3. Optionally refine drift/gap notes, then run `validate_trend_output.py` once and terminate when `valid: true`.
