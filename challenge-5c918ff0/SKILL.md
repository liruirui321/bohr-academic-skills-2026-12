---
name: multi-database-federated-search
version: 1.0.0
description: >-
  Source-bound multi-database federated literature search, schema normalization,
  cross-source deduplication, and field-level provenance skill (challenge-5c918ff0).
  Adapts queries to Crossref/EuropePMC/publisher/local exports, normalizes heterogeneous
  fields while distinguishing missing vs. unknown values, merges duplicate works with
  deterministic precedence and conflict logs, isolates organizer-local incremental import
  states, and reports source-level degradation or coverage gaps without fabricating
  live remote coverage or missing metadata.
---

# Multi-Database Federated Search & Merge Provenance (`challenge-5c918ff0`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied Crossref/EuropePMC/publisher responses, retained reference graphs, incremental import states, CSV/TSV exports, or PDFs). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate live remote coverage or unverified full-text/citation state.

---

## Step 1 — Inventory Sources, Query Adaptations & Import States

Run the zero-dependency multi-database normalizer and merger first:
```bash
python3 -B /skills/weekly-skill/scripts/merge_multidb.py \
  --input-dir /input \
  --out /app/work/multidb_merge.json \
  --md-out /app/work/multidb_report.md
```
Confirm from `/app/work/multidb_merge.json`:
- `case_id`, `output_contract`, and every source database payload (`crossref`, `europepmc`, `publisher`, local snapshots) plus any `incremental_import_states`.
- Separate `source_execution_log[]` (actual database query records and failure/rate-limit/unavailable statuses) from `incremental_import_states[]` (organizer-local batch ingestions).

---

## Step 2 — Normalize Heterogeneous Fields & Missing vs. Unknown Semantics

Map every source record to the canonical schema in [field-mapping-rules.json](references/field-mapping-rules.json):
- Standardize `doi` (lowercase, no URL prefix), `pmid`, `pmcid`, `arxiv_id`, `authors[]`, `journal`, `year`, `publication_type`, and `title`.
- Explicitly distinguish **missing in source** (`"missing_in_source"`) from **unknown/unparsed** (`"unknown_unparsed"`)—never silently coerce missing fields to `0`, `"N/A"`, or guessed values.
- Flag retracted or withdrawn records (`retracted_flag: true`) without silently discarding them.

---

## Step 3 — Deduplicate & Resolve Field Conflicts Deterministically

1. Deduplicate across databases via Tier 1 (`doi`, `pmid`, `pmcid`, `arxiv_id` gated by `title_sim >= 0.55` to block ID collisions) and Tier 2 (`norm_title` Jaccard `>= 0.86` + compatible first-author surname & year `<= 1`).
2. Merge duplicate records into `merged_records[]` using deterministic source priority from [field-mapping-rules.json](references/field-mapping-rules.json).
3. Record **per-field provenance** (`field_provenance`: `{field: winning_source_db}`) and log every cross-DB disagreement (e.g., conflicting publication year, journal name, or title) in `field_conflicts[]` and `manual_arbitration_queue[]`.
4. Enforce count conservation:
   - `raw_total_records >= merged_unique_records + duplicates_merged_count` (exact equality when all records belong to merged clusters: `raw_total_records - duplicates_merged_count == merged_unique_records`).

---

## Step 4 — Quantify Single-DB Unique Coverage & Degraded Sources

1. Compute `source_coverage_summary[]` showing per-database `raw_hits`, `unique_only_hits` (works found exclusively in that database), `missing_field_rates`, and `degradation_status` (`ok`, `rate_limited`, `unavailable`, `schema_changed`, `offline_snapshot_only`).
2. Explicitly declare offline/local boundaries (`live_remote_coverage: "not_checked_offline"`, `global_novelty_claim: false`).
3. Write `/app/output/result.json` matching [output-schema.json](references/output-schema.json).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_multidb_output.py \
  --case-json /input/case.json \
  --merge-json /app/work/multidb_merge.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (record count imbalance, missing `field_provenance`, unlogged cross-DB conflict, silent source failure, ungrounded `verbatim_excerpt`, false live/novelty claim, or placeholder text) until exit code `0`.

For source precedence, conflict arbitration, and failure degradation rules, read [multidb-playbook.md](references/multidb-playbook.md).
