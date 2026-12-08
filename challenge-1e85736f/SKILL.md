---
name: literature-discovery-tracker
version: 1.2.0
description: >-
  Source-bound scientific literature discovery, incremental snapshot diffing
  (new_since_snapshot, updated_or_superseded, retracted_or_corrected, carryover),
  multi-format ingest (.json/.jsonl/.bib/.ris/.xml/.csv/.tsv/.pdf), homonym &
  differing-DOI guards, superseded-preprint & false-freshness guards, velocity
  ranking, and idempotent alert digest skill (challenge-1e85736f). Resiliently
  discovers [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .].
---

# Literature Discovery & Incremental Tracker (`challenge-1e85736f`)

Track incremental literature updates across supplied `case.json`, `task.md`, Crossref/EuropePMC/OpenAlex/PubMed/arXiv payloads, `.jsonl`/`.bib`/`.ris`/`.xml`/`.csv`/`.tsv`/`.pdf`, `prior_snapshot`, and `incremental_import_states`. Work under `/app/work`, deliver `/app/output/result.json`, and never fabricate live coverage or global latest-publication claims.

---

## Step 1 — Auto-Discover Feeds & Normalize Cutoff Windows

Run the zero-dependency tracker (auto-discovers `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty/hidden-only directories; emits symmetric `result.json` with `--emit-result`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/track_literature_updates.py \
  --out /app/work/tracking_analysis.json \
  --md-out /app/work/tracking_report.md \
  --emit-result --out-dir /app/output
```
Verify in `/app/work/tracking_analysis.json`:
- `subscription_summary` (`window_start`, `window_end`, UTC-normalized `timezone`), `inventory`, and `retry_ledger` (rate-limits, HTTP/parse errors, or feed degradation).
- Isolate `organizer_local_import` (`incremental_import_states`) from external `query_feed` counts.

---

## Step 2 — Deduplicate Safely & Build Canonical Version Chains

1. Normalize `doi`, `arxiv_base` + `arxiv_ver`, `pmid`, `pmcid`, and CJK-aware `(norm_title, author_sig, year)` fingerprints.
2. **Homonym & collision guards**: never merge differing non-preprint DOIs/PMIDs or distinct first-author given names (`Wang, Li` vs `Wang, Lei`). Flag shared IDs with divergent titles (`Jaccard < 0.50`) as `identifier_conflict`.
3. Group same-batch and cross-snapshot copies (`retracted > erratum > published > online_first > preprint`) without double-counting in `unique_canonical_items`, `superseded_preprints[]`, and `version_chains[]`.

---

## Step 3 — Snapshot Diffing & False-Freshness Guards

Classify against `prior_snapshot` per [tracking-playbook.md](references/tracking-playbook.md) and [update-taxonomy.json](references/update-taxonomy.json):
- `new_since_snapshot` (`new_discovery`) & `updated_or_superseded` (`version_update` / `superseded_preprint`): unseen or stage-upgraded inside UTC `[window_start - grace, window_end]`.
- `retracted_or_corrected` (`retraction_or_erratum`): always flagged in `uncertainties[]` and `false_freshness_guards[]` (`retracted_masquerade`) when carrying recent dates.
- `carryover` (`duplicate_suppressed`), `delayed_ingest_backfill` (`backfill_without_novelty`), `old_literature_noise` (`reissued_old_work`), and `unclassified_or_error` (`stale_unverified`).

---

## Step 4 — Velocity Ranking, Symmetric Output & Validation

1. Emit `ranked_discoveries[]`, `topic_velocity[]`, idempotent `alerts[]` (`delivered_alert_keys` respected), and `monitoring_digest`.
2. Enforce symmetric top-level keys (`case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`) per [output-schema.json](references/output-schema.json). Never leak `output_contract` path specs (`result.json` / `result_json`) as top-level keys, and emit zero unrequested sidecars in `/app/output`.
3. Clean solvable cases emit `status="success", uncertainties=[]`; trap cases emit `status="partial"` with verbatim `evidence[]` and concrete `uncertainties[]`.
4. Run deterministic validation until exit `0` (supports the same auto-discovery without hardcoded `/input` flags):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_tracking_output.py \
  --analysis-json /app/work/tracking_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (count imbalance, leaked duplicate or path spec, missing idempotency key, ungrounded excerpt, false global claim, or placeholder text) before delivery.

## Reference Files
- [tracking-playbook.md](references/tracking-playbook.md), [update-taxonomy.json](references/update-taxonomy.json), [config-schema.json](references/config-schema.json), [output-schema.json](references/output-schema.json).
