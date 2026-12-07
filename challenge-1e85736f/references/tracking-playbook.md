# Literature Discovery & Incremental Tracking Playbook (`challenge-1e85736f`)

## 1. Multi-Format Ingest & Timezone-Aware Cutoff Windows
- Ingest `.json` (Crossref/EuropePMC/OpenAlex/snapshots), `.jsonl`/`.ndjson`, `.bib`, `.ris`, `.xml` (PubMed + arXiv Atom), `.csv`/`.tsv`, and `.pdf`.
- Normalize ISO-8601 timestamps with offsets (`+09:00`, `UTC`, IANA zones) to UTC dates before checking `[window_start - lookback_grace_days, window_end]`.
- Distinguish `published_date` vs `indexed_date`:
  - `new_since_last_run` (`new_discovery` / `version_update`): unseen or upgraded in `[window_start - grace, window_end]`.
  - `delayed_ingest_backfill`: `published_date < window_start - grace` while `indexed_date` is in-window—never inflate `new_discovery`.
  - `stale_unverified`: missing both dates or out-of-window undated record.

## 2. Publication Stages, Superseded Preprints & False-Freshness Guards
- Classify `publication_stage`: `published` > `online_first` (ahead-of-print / early access) > `preprint` > `unknown`.
- Group same-batch copies so `published`/`online_first` wins regardless of input file order; mark superseded preprints in `superseded_preprints[]` (`cutoff_delta_tag: "superseded_preprint"`) and link via `version_chains[]`.
- Enforce `false_freshness_guards[]`: block `retracted_masquerade` (retracted papers with recent dates) and `reissued_old_work` (`reissued`/`republished`/`original_publication_year` < `window_start.year - 1`) from `new_discovery`.
- Flag `identifier_conflict` when shared DOI/PMID has divergent titles (`Jaccard < 0.50`).

## 3. Velocity Ranking, Idempotent Digest & Boundary
- Rank actionable discoveries in `ranked_discoveries[]` via grounded `keyword_relevance`, `citation_velocity_per_month` (only when citation counts exist in input), `venue_freshness_weight`, and recency; track `topic_velocity[]`.
- Compute `idempotency_key = sha256(subscription_id|window_id|canonical_key|update_class)[:16]`, honor `delivered_alert_keys`, emit `monitoring_digest`, and separate `organizer_local_import` from `query_feed`.
- Never fabricate live remote coverage or global latest-publication completeness.
