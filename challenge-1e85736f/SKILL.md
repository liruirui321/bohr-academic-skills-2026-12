---
name: literature-discovery-tracker
version: 1.0.0
description: >-
  Source-bound scientific literature discovery, incremental watermark tracking, cross-source
  deduplication, and version-chain alert skill (challenge-1e85736f). Compares current
  Crossref/EuropePMC/publisher/arXiv/local payloads against prior snapshot watermarks,
  separates genuine new discoveries from preprint-to-published transitions, retractions/errata,
  delayed-ingest backfills, and stale noise, isolates organizer-local incremental import states
  from feed deltas, and guarantees idempotent alert digests without fabricating live coverage
  or global novelty.
---

# Literature Discovery & Incremental Tracker (`challenge-1e85736f`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied source documents, Crossref/EuropePMC/publisher snapshots, retained reference graphs, subscription configs, and incremental import state files). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate live remote coverage, global novelty/latest-publication claims, or missing metadata.

---

## Step 1 — Inspect Subscription Scope, Windows & Local Sources

Run the zero-dependency tracker first to inventory `/input` and compute deterministic deltas:
```bash
python3 -B /skills/weekly-skill/scripts/track_literature_updates.py \
  --input-dir /input \
  --out /app/work/tracking_analysis.json \
  --md-out /app/work/tracking_report.md
```
Confirm from `/app/work/tracking_analysis.json`:
- `case_id`, `output_contract`, and the subscription topics, time windows (`window_start`, `window_end`, timezone), and lookback/backfill rules in `case.json` and `task.md`.
- Actual local files discovered (PDFs, Crossref/EuropePMC/publisher JSON/XML, retained reference graphs, prior snapshot watermarks, and any `incremental_import_states`).
- **Never claim global latest-publication coverage or live remote freshness** when operating on local/frozen snapshots or finite API payloads.

---

## Step 2 — Normalize Identifiers & Build Canonical Version Keys

1. Normalize every record's identifiers:
   - `doi` (strip `https://doi.org/` / `http://dx.doi.org/`, lowercase)
   - `arxiv_base_id` (strip `v\d+` suffix) while preserving `arxiv_version` (`v1`, `v2`, ...)
   - `pmid`, `pmcid`
   - Fallback fingerprint: `(norm_title, first_author_surname, year)` plus title token Jaccard >= 0.88 when author surname or year agrees.
2. Assign a deterministic `canonical_key` (`doi:...`, `arxiv:...`, `pmid:...`, `pmcid:...`, or `tay:...`).
3. Detect cross-source duplicates (e.g., same paper appearing in Crossref, EuropePMC, and publisher JSON) and preserve all source provenance pointers without overwriting conflicting metadata silently.

---

## Step 3 — Diff Against Watermark & Classify Every Candidate

Compare normalized current-batch items against `prior_snapshot` using strict rules in [tracking-playbook.md](references/tracking-playbook.md) and [update-taxonomy.json](references/update-taxonomy.json):
- `new_discovery`: not present in `prior_snapshot`, publication/first-seen date lies inside `[window_start, window_end]`, and not retracted.
- `version_update`: `canonical_key` existed in `prior_snapshot` (or matches preprint-to-published pair) with a material upgrade (`preprint` -> `published_journal`, `v1` -> `v2`, or newly assigned DOI/journal).
- `retraction_or_erratum`: record carries retraction, withdrawal, erratum, or corrigendum signal (always elevated for alert/audit).
- `delayed_ingest_backfill`: `published_date < window_start` while `indexed_date` / `created_date` lies inside `[window_start, window_end]`—**never mislabel as brand-new global publication**.
- `old_literature_noise`: both publication and index dates precede `window_start`, or record falls outside subscription scope/time window.
- `duplicate_suppressed`: already delivered in `prior_snapshot` with identical version/status, or secondary copy within the current batch.
- Separate `organizer_local_import` (`incremental_import_states`) from `query_feed` discoveries so local batch imports are never confused with external discovery gains.

---

## Step 4 — Generate Idempotent Alert Digest & Provenance Ledger

1. Build `alerts[]` containing only unsuppressed actionable items (`new_discovery`, `version_update`, `retraction_or_erratum`, and optionally flagged `delayed_ingest_backfill` per subscription policy).
2. Compute a deterministic `idempotency_key` (`sha256` over `subscription_id|window_id|canonical_key|update_class`) so re-running the same window never triggers duplicate notifications.
3. Log all source errors (rate limits, timeouts, missing dates, timezone mismatches, identifier conflicts) in `uncertainties[]` and `retry_ledger[]`.
4. Assemble `/app/output/result.json` with `case_id`, all `output_contract` fields, `result`, `evidence[]` (verbatim excerpts grounded in input files), `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_tracking_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/tracking_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (count conservation mismatch, suppressed duplicate leaked to `alerts`, delayed backfill mislabeled as fresh novelty, missing idempotency key, ungrounded `verbatim_excerpt`, false live/global-latest claim, or placeholder text) until exit code `0`.

For detailed matching thresholds, timezone/backfill handling, and alert suppression policies, read [tracking-playbook.md](references/tracking-playbook.md).
