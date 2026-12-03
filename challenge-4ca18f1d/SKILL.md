---
name: academic-bilingual-terminology-curator
version: 1.0.0
description: >-
  Bilingual (Chinese-English) scientific terminology library curator and
  auditor skill (challenge-4ca18f1d, Writing 25). Builds, audits, and maintains
  verifiable term tables (terms.json, pending.json, sources.json, evidence.json,
  changes.json, run-log.json, summary.md) with strict source-card deduplication,
  verbatim excerpt grounding, pending error codes, and zero fabrication.
---

# Academic Bilingual Terminology Library Curator

Follow this 7-step protocol for every case (`audit`, `build`, or `maintain`). Read paths relative to the case's `input.json`, write outputs only to the configured `output_directory` (never overwrite input materials), and never use network access or fabricate citations when operating offline.

---

## Step 1 — Parse Task Contract, Domain Scope, and Mode (`audit` / `build` / `maintain`)

Inspect `input.json` and referenced materials first using the zero-dependency inspector:
```bash
python3 /skills/weekly-skill/scripts/inspect_term_case.py \
  --input-json /path/to/input.json \
  --out /app/work/case_inspection.json
```
Confirm:
- `mode`: `audit` (C01 review existing table), `build` (C02 curate new terms from sources), or `maintain` (C03 update old table per `change-requests.json`).
- `domain`, `subfield`, `scope`, `target_term_count`, `network_policy` (`offline_materials_only`), and `output_directory`.

---

## Step 2 — Deduplicate Sources & Pair `sources.json` with `source-cards/`

- Treat each `sources.json` entry and its corresponding file under `source-cards/` as **one single source** (`work_id`), NEVER double-counting them as two independent references.
- When two source entries point to the same paper (matching DOI, normalized title, or duplicate portal note), assign both entries the **same canonical `work_id`** and document the consolidation in `sources.json` and `changes.json`.
- Record accurate `read_scope` (e.g., `excerpt_only`, `abstract_only`, `card_only`)—never claim `full_text` unless full text was actually provided and read.

---

## Step 3 — Verify Verbatim Excerpts & Bilingual Alignment

- Populate `evidence.json` using exact `excerpt_id`, verbatim `quote` copied strictly from local `sources.json`/`source-cards/`, exact `locator`, `support_type` (`term_usage` | `definition` | `bilingual_mapping`), and concise `concept_note`.
- **NEVER put editorial paraphrases inside `quote`.**
- Remember: **keyword occurrence != verified definition**. If a source mentions a term without defining it or clarifying its usage boundary, do not mark it as `definition` support.

---

## Step 4 — Curate `terms.json` & Quarantine Unverified Items into `pending.json`

For every candidate term:
- Include required fields verbatim: `term_id`, `zh`, `en`, `subfield`, `definition`, `usage_boundary`, `aliases`, `evidence_ids`, `status`, `status_reason`, plus `"review_status": "unreviewed"` (keep curator `"status": "collected"` strictly separate from expert review approval).
- Merge true orthographic variants (singular/plural, standard abbreviations) into `aliases`; **NEVER force-merge distinct scientific concepts**.
- Route any entry with insufficient evidence, missing definition, concept conflict, or unavailable full text into `pending.json` (`"status": "pending"`) with one canonical `pending_code` in `{missing, unread, access_failed, concept_mismatch}` and a clear explanation in `status_reason`.
- **NEVER pad or invent terms to hit `target_term_count`.**

---

## Step 5 — Audit & Maintain Continuity (`changes.json`, Zero Silent Deletions)

In `audit` and `maintain` modes:
- Preserve existing stable `term_id` values whenever possible and increment `library_version`.
- Every pre-existing `term_id` from `existing-library.json` MUST remain traceable: kept in `terms.json`, moved to `pending.json`, or merged with explicit `merged_into` in `changes.json`.
- Record `before`, `after`, `reason`, `evidence_ids`, and `actor` (`agent` or `human`) for every addition, revision, merge, or pending demotion. (For `build`, write `{"changes": []}` if empty.)

---

## Step 6 — Emit Complete 7-File Output Bundle + `raw/` Snapshot & Honest `run-log.json`

Write all 7 contract files into `output_directory` (creating empty array JSONs rather than omitting files when `pending` or `changes` is empty):
`terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, `summary.md`.
- Preserve raw machine outputs under `<output_directory>/raw/` if human review edits are applied later.
- In `run-log.json`, record actual model, tools, `mode`, `network_used: false` (for offline tasks), `started_at`, `finished_at`, `human_revisions`, and known limitations (e.g., unavailability of paywalled full texts). Never claim live web search when offline.

---

## Step 7 — Run 12-Point Deterministic Integrity Validation Before Delivery

```bash
python3 /skills/weekly-skill/scripts/validate_term_bundle.py \
  --out-dir <output_directory> \
  --input-json /path/to/input.json
```
Fix any non-zero exit error (dangling IDs, unbacked terms, paraphrased quotes, duplicate same-paper portals, silent deletions, or false online/approval claims) and re-validate until exit code `0`.

For detailed decision rules on C01–C03 and edge cases, read [terminology-playbook.md](references/terminology-playbook.md).
