---
name: literature-discovery-tracker
version: 1.1.0
description: >-
  Source-bound scientific literature discovery, incremental watermark tracking, multi-format
  ingest (.json/.jsonl/.bib/.ris/.xml/.csv/.tsv), publication-stage differentiation
  (published/online_first/preprint), superseded-preprint & false-freshness guards,
  keyword/citation velocity ranking, and idempotent alert digest skill (challenge-1e85736f).
  Never fabricates live remote coverage or global novelty.
---

# Literature Discovery & Incremental Tracker (`challenge-1e85736f`)

Follow this 5-step protocol for `/input/case.json`, `/input/task.md`, and supplied Crossref/EuropePMC/OpenAlex/PubMed/arXiv payloads, `.jsonl`/`.bib`/`.ris`/`.xml`/`.csv`/`.tsv` feeds, prior snapshots, and `incremental_import_states`. Work under `/app/work`, write final deliverables to `/app/output/result.json` (`case_id` + all `output_contract` fields), and never fabricate live coverage or global novelty.

---

## Step 1 — Ingest Multi-Format Feeds & Normalize Cutoff Windows

Run the zero-dependency incremental tracker first:
```bash
python3 -B /skills/weekly-skill/scripts/track_literature_updates.py \
  --input-dir /input \
  --out /app/work/tracking_analysis.json \
  --md-out /app/work/tracking_report.md
```
Confirm from `/app/work/tracking_analysis.json`:
- `case_id`, `output_contract`, `subscription_summary` (`window_start`, `window_end`, UTC-normalized `timezone`), and `inventory` across `.json`, `.jsonl`, `.bib`, `.ris`, `.xml`, `.csv`/`.tsv`, and `.pdf`.
- Separate `organizer_local_import` from `query_feed` discoveries; never claim global latest-publication coverage.

---

## Step 2 — Classify Publication Stages & Canonical Version Chains

1. Normalize `doi`, `arxiv_base` + `arxiv_ver`, `pmid`, `pmcid`, and CJK-aware `(norm_title, first_author_surname, year)` fingerprints. Flag `identifier_conflict` when shared IDs have divergent titles (`Jaccard < 0.50`).
2. Assign fine-grained `publication_stage` (`published`, `online_first` / early-access, `preprint`, `erratum`, `retracted`, `unknown`).
3. Group same-batch and cross-snapshot copies so `published`/`online_first` supersedes `preprint` regardless of file order, populating `superseded_preprints[]` and `version_chains[]`.

---

## Step 3 — Apply Cutoff-Window Delta & False-Freshness Guards

Compare against `prior_snapshot` using rules in [tracking-playbook.md](references/tracking-playbook.md) and [update-taxonomy.json](references/update-taxonomy.json):
- `new_discovery` / `version_update` (`new_since_last_run`): unseen or stage-upgraded items inside UTC `[window_start - grace, window_end]`.
- `retraction_or_erratum` (`retraction_or_erratum_alert`): retracted/withdrawn/erratum records—always flagged in `uncertainties[]` and `false_freshness_guards[]` (`retracted_masquerade`) if carrying recent dates.
- `delayed_ingest_backfill` & `reissued_old_work`: older works (`published_date < window_start - grace` or `reissued`/`original_publication_year`) blocked from `new_discovery`.
- `unclassified_or_error` (`stale_unverified`): missing both dates or unverified window membership.

---

## Step 4 — Rank Velocity, Deduplicate Alerts & Deliver Output

1. Emit `ranked_discoveries[]` (grounded `keyword_relevance`, `citation_velocity_per_month`, `venue_freshness_weight`) and `topic_velocity[]`.
2. Build `alerts[]` with deterministic `idempotency_key`, respecting `delivered_alert_keys` (`already_notified`), and summarize in `monitoring_digest` + `freshness_breakdown`.
3. Set `status` = `"success"` when clean or `"partial"` when retractions, fetch errors, ID collisions, or missing dates occur. Assemble `/app/output/result.json` per [output-schema.json](references/output-schema.json).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_tracking_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/tracking_analysis.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (count conservation mismatch, leaked suppressed duplicate, missing idempotency key, ungrounded excerpt, false global-latest claim, or placeholder text) until exit `0`. See [tracking-playbook.md](references/tracking-playbook.md).
