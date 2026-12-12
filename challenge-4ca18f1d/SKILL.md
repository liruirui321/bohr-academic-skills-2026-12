---
name: academic-bilingual-terminology-curator
version: 2.0.0
description: >-
  Bilingual (Chinese-English) scientific terminology library curator and auditor skill
  (challenge-4ca18f1d, Writing 25). Builds, audits, and maintains verifiable term tables
  (terms.json, pending.json, sources.json, evidence.json, changes.json, run-log.json,
  summary.md) or symmetric result.json with source-card deduplication, verbatim quote
  grounding, pending error codes, honest offline status, and zero fabrication.
---

# Academic Bilingual Terminology Library Curator (`challenge-4ca18f1d`)

Follow this 5-step protocol for `audit` (C01), `build` (C02), and `maintain` (C03). Scripts auto-discover `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]` (skipping empty or `.DS_Store`-only dirs). Never overwrite inputs, never use network offline, and never leave unrequested sidecars in `/app/output/`.

---

## Step 1 — Inspect Task Contract, Mode & Source Deduplication

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_term_case.py \
  --out /app/work/case_inspection.json
```

Inspect `/app/work/case_inspection.json`:
- Confirm `mode` (`audit` | `build` | `maintain`), `domain`, `subfield`, `scope`, `target_term_count`, `network_policy`, `canonical_sources`, `pending_triggers`, and `existing_term_issues`.
- Treat each `sources.json` entry and its `source-cards/` file as **one source** (`work_id`); never double-count.
- Assign entries sharing a DOI or normalized title the **same `work_id`**; log exact `read_scope` (`excerpt_only`, `abstract_only`, `card_only` — never claim `full_text` without full text).

---

## Step 2 — Verify Verbatim Excerpts & Bilingual Alignment

- Populate `evidence.json` with `evidence_id`, `term_id`, `source_id`, `excerpt_id`, **verbatim `quote`** copied strictly from local `sources.json` / `source-cards/`, `locator`, `support_type` (`term_usage` | `definition` | `bilingual_mapping`), and `concept_note`.
- **NEVER put editorial paraphrases inside `quote`**. Keyword occurrence alone does NOT establish `definition` support.

---

## Step 3 — Curate `terms.json`, Quarantine `pending.json` & Track `changes.json`

- Emit required fields on every term: `term_id`, `zh`, `en`, `subfield`, `definition`, `usage_boundary`, `aliases`, `evidence_ids`, `status`, `status_reason`, plus `"review_status": "unreviewed"` (keep `"status": "collected"` strictly separate from expert review approval).
- Merge true orthographic variants into `aliases`; **NEVER force-merge distinct concepts** or pad terms to hit `target_term_count`.
- Route entries with missing definition, insufficient evidence, conflict, or unavailable full text to `pending.json` (`"status": "pending"`) with canonical `pending_code` in `{missing, unread, access_failed, concept_mismatch}` and clear `status_reason`.
- In `audit`/`maintain`, preserve pre-existing `term_id`s (or log `merged_into`, `before`, `after`, `actor` in `changes.json`)—zero silent deletions.

---

## Step 4 — Emit Complete Output Bundle & Honest `status`

Write all 7 contract files into `output_directory` (empty array JSONs for empty `pending`/`changes`; raw machine snapshots in `raw/` only when requested; zero junk in `/app/output/`):
`terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json` (`network_used: false` offline), `summary.md`.
- When single-file `result.json` output is contracted (`--emit-result --out-dir /app/output`), emit symmetric keys (`case_id`, `mode`, `domain`, `subfield`, `deliverable`, `canonical_sources`, `pending_triggers`, `existing_term_issues`, `result`, `evidence`, `status`, `status_reason`, `uncertainties`).
- **`status` contract**: `"success"` (`uncertainties: []`) when inputs are readable and deliverables complete; `"partial"` (`uncertainties: [...]`) only when required inputs are missing, empty, or unreadable.

---

## Step 5 — Run Deterministic 12-Point & Sidecar Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_term_bundle.py \
  --out-dir /app/output \
  --report /app/work/validation_report.json
```

Fix any exit `1` error (missing files, dangling IDs, paraphrased quotes, duplicate same-paper `work_id`, silent deletions, `TODO`/`TBD`, unrequested sidecars, false online/approval claims) before delivery.

References: [terminology-playbook.md](references/terminology-playbook.md) · [config-schema.json](references/config-schema.json) · [output-schema.json](references/output-schema.json) · [walkthrough.md](examples/walkthrough.md).
