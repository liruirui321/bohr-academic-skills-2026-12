---
name: research-frontier-trend-analyzer
version: 2.1.0
description: >-
  Source-bound research frontier, volume-adjusted CAGR & emergence velocity,
  bursting-keyword & co-occurrence cluster extraction, terminology drift, and
  exclusion-backed gap detection skill (challenge-073af7d3). Auto-discovers
  /input or workspace corpora (JSON/JSONL/CSV/TSV/BibTeX/RIS), honors live
  output_contract, and runs non-deadlocking validation.
---

# 研究前沿与趋势分析 | Research Frontier & Trend Analyzer (`challenge-073af7d3`)

Execute this **4-step deterministic pipeline** to analyze temporal corpora and write **`/app/output/result.json`**, preserving `case_id` and every live `output_contract` field/file.

> **Core Integrity Rules (去重 · 消偏 · 识别漂移 · 边界透明)**:
> 1. **Exact Deduplication & Date-Stage Provenance**: Deduplicate by DOI/PMID/normalized title+year; preserve `unknown_year` counts so sums conserve; separate `published_print`, `online_first`, `preprint`.
> 2. **Volume-Adjusted Growth & Small-N Guard**: Compute time-windowed `cagr`, `share_delta`, and `volume_adjusted_velocity` so overall corpus growth does not masquerade as topic acceleration; classify `N < 5` bins as `small_sample_fluctuation`.
> 3. **Lifecycle, Burst & Terminology Drift**: Classify `emerging`, `accelerating`, `mature_plateau`, `declining`, `terminology_drift`; extract `bursting_keywords`, `cooccurrence_clusters`, and shared-method/context `terminology_drift_pairs`.
> 4. **Multi-Criteria Reps, Gaps & Bias Caveats**: Select reps across foundational, recent-shift, negative/failure, benchmark, and bridge roles; back gaps with `exclusion_evidence`; report finite snapshot coverage, survivorship, and venue bias.

## Step 1 — Auto-Discover Corpus, Deduplicate & Analyze Trends (~1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_research_trends.py \
  --out /app/work/trend_analysis.json \
  --md-out /app/work/trend_report.md
```
Auto-discovers `/input`, `/app/input`, `./input`; parses JSON/JSONL/CSV/TSV/BibTeX/RIS and computes temporal metrics, bursting keywords, clusters, and drift pairs.

## Step 2 — Build Contract-Compliant Deliverable (<1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_trend_contract.py \
  --analysis-json /app/work/trend_analysis.json \
  --out-dir /app/output
```
Packages `temporal_trends`, `topic_evolution`, `bursting_keywords`, `cooccurrence_clusters`, `representative_works`, `research_gaps`, `bias_and_coverage_caveats`, `evidence[]`, and `uncertainties[]` into `/app/output/result.json`.

## Step 3 — Targeted Polish

Inspect `/app/output/result.json` and refine only if needed:
- Confirm `topic_evolution[]` separates volume-adjusted decline from true acceleration and `terminology_drift`.
- Confirm `research_gaps[]` cite `supporting_record_ids[]` and state local corpus boundaries.

## Step 4 — Non-Deadlocking Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_trend_output.py \
  --analysis-json /app/work/trend_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Fix real issues from `warnings[]` in at most one pass, then stop.
- **Exit 1**: Fires only on missing/invalid `result.json`, empty payload, `case_id` mismatch, missing `output_contract`, or `TODO`/`TBD` placeholders.

## Status & Reference Guide

| Dimension | Values / Rules |
| --- | --- |
| `status` | `success` (sufficient multi-year corpus, 0 `unknown_year`, all bins `N>=5`); `partial` (`N<5`, `unknown_year`, or sparse span); `cannot_determine` / `failed` |
| `signal_classification` | `sustained_inflection`, `small_sample_fluctuation` (`N<5`), `steady_plateau`, `insufficient_span` |
| `evolution_type` | `emerging`, `growing`, `merging`, `splitting`, `declining`, `terminology_drift` |
| `selection_criterion` | `foundational_method`, `recent_frontier_shift`, `regime_boundary_case`, `benchmark_dataset`, `negative_or_failure_study`, `high_centrality_bridge` |
| References | [trend-gap-taxonomy.json](references/trend-gap-taxonomy.json), [trend-analysis-playbook.md](references/trend-analysis-playbook.md), [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json) |

## Fast Execution Guardrails
1. Run `analyze_research_trends.py` -> `build_trend_contract.py` -> targeted drift/gap polish -> `validate_trend_output.py` once.
2. Stop immediately upon `valid: true` (`critical_errors == []`).
