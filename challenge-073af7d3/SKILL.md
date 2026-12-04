---
name: research-frontier-trend-analyzer
version: 1.0.0
description: >-
  Reproducible research frontier and temporal trend analysis skill (challenge-073af7d3).
  Deduplicates multi-source literature records, normalizes publication years while tracking
  date-stage provenance (print, online-first, preprint, unknown), computes exact annual counts
  and topic shares with small-N fluctuation warnings, tracks topic emergence/merging/splitting/
  decline separately from terminology drift, selects stage-representative works via explicit
  multi-criteria rules (not citation count alone), and verifies research gaps with exclusion
  evidence rather than equating search misses to gaps.
---

# Research Frontier & Trend Analyzer (`challenge-073af7d3`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied multi-year bibliographic/full-text corpora). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never pass off top-N keyword hits as a frontier or search omissions as research gaps.

---

## Step 1 — Deduplicate Corpus, Normalize Years & Compute Annual Metrics

Run the zero-dependency temporal trend analyzer first:
```bash
python3 -B /skills/weekly-skill/scripts/analyze_research_trends.py \
  --input-dir /input \
  --out /app/work/trend_analysis.json \
  --md-out /app/work/trend_report.md
```
Confirm from `/app/work/trend_analysis.json`:
- `case_id`, `output_contract`, `deduplicated_record_count`, and `unknown_year_count`.
- Publication date provenance breakdown (`published_print`, `online_first`, `preprint`, `unknown_year`) and how preprint/online-first boundaries affect edge years.
- Exact annual counts, topic shares, and YoY deltas—**never fabricate trend numbers or drop `unknown_year` records silently**.

---

## Step 2 — Separate Real Inflections from Small-Sample Fluctuations

1. Inspect `temporal_trends[]` across years and defined time slices.
2. Tag each segment's `signal_classification` (`sustained_inflection`, `small_sample_fluctuation`, `steady_plateau`, `insufficient_span`). When annual count `N < 5`, explicitly warn against over-interpreting relative percentage spikes.

---

## Step 3 — Track Topic Evolution vs. Terminology Drift

In `topic_evolution[]`, classify topic transitions across time slices using [trend-gap-taxonomy.json](references/trend-gap-taxonomy.json) (`emerging`, `growing`, `merging`, `splitting`, `declining`, `terminology_drift`).
- Explicitly verify whether a new term represents a genuine conceptual/methodological branch or merely a **synonym rename / polysemy** (`terminology_drift`).

---

## Step 4 — Select Multi-Criteria Representative Works & Verify Research Gaps

1. In `representative_works[]`, cover **every stage/time slice** and attach an explicit `selection_criterion` (`foundational_method`, `high_citation_anchor`, `recent_frontier_shift`, `contradictory_benchmark`, `long_tail_originator`)—never rank purely by raw total citations.
2. In `research_gaps[]`, document only gaps backed by `gap_type`, `search_scope_checked`, `exclusion_evidence`, and `supporting_record_ids[]` (recurring open problems, method failure regimes, or unresolved conflicts)—**never equate 0 search hits to a true research gap**.
3. Assemble `/app/output/result.json` with grounded `evidence[]` and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_trend_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/trend_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (annual count sum mismatch, citation-only representative selection, unsubstantiated research gap without exclusion evidence, ungrounded `verbatim_excerpt`, global frontier overclaim, or placeholder text) until exit code `0`.

For slice construction, terminology-drift checks, and gap criteria, read [trend-analysis-playbook.md](references/trend-analysis-playbook.md).
