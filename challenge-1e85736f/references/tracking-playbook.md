# Literature Discovery & Incremental Tracking Playbook (`challenge-1e85736f`)

## 1. Watermark & Window Rules
- Always record `window_id`, `window_start`, `window_end`, and `timezone` (normalize to UTC ISO-8601 when comparing timestamps).
- Distinguish **two independent dates** on every record:
  - `published_date`: original publication/preprint posting date.
  - `indexed_date` (or `created_date` / `deposited_date`): database ingestion timestamp.
- A record belongs to `new_discovery` only if:
  1. Its `canonical_key` was absent from `prior_snapshot`, AND
  2. Its `published_date` falls within `[window_start - lookback_grace_days, window_end]` (or `published_date` is missing and `indexed_date` is in-window, in which case an uncertainty flag `missing_published_date` must be attached).
- If `published_date < window_start` while `indexed_date` is within `[window_start, window_end]`, classify as `delayed_ingest_backfill` and do NOT inflate `new_discovery_count`.

## 2. Canonical Key & Cross-Source Version Linking
1. Primary key priority:
   - `doi:{norm_doi}`
   - `arxiv:{arxiv_base_id}` (version suffix `v1`/`v2` stripped for grouping, preserved in `version_label`)
   - `pmid:{norm_pmid}`
   - `pmcid:{norm_pmcid}`
   - Fallback: `tay:{norm_title}|{first_author_surname}|{year}`
2. Cross-key linking:
   - If a journal record shares `(norm_title, first_author_surname)` (or title Jaccard >= 0.88 and author surname matches) with an earlier `arxiv` preprint in `prior_snapshot` or current batch, link them under one `version_chain` (`preprint -> published_journal`) and classify as `version_update` rather than emitting a separate `new_discovery`.
3. Identifier conflict handling:
   - If two records share a `doi` or `pmid` but have divergent normalized titles (Jaccard < 0.50) or years differing by > 2, flag `identifier_conflict` in `uncertainties[]` and avoid auto-merging silently.

## 3. Alert Suppression & Idempotency
- Suppress `duplicate_suppressed` and `old_literature_noise` from `alerts[]`.
- Every emitted alert receives `idempotency_key = sha256(subscription_id + "|" + window_id + "|" + canonical_key + "|" + update_class)[:16]`.
- Re-running the same input window produces identical `idempotency_key`s and marks `already_notified` if present in `delivered_alert_keys`.

## 4. Local vs Live Remote Boundary
- Never claim global literature completeness or live remote database freshness when operating on frozen `/input` payloads or organizer-local `incremental_import_states`.
- Explicitly separate `query_feed` discoveries from `organizer_local_import` items.
