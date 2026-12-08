---
name: literature-auto-classifier
version: 2.2.0
description: >-
  Bilingual (CN+EN) source-bound literature and material auto-classification skill
  (challenge-666fefb0). Parses flat and hierarchical taxonomies with parent-child
  consistency, applies word-boundary and negation-aware keyword provenance, calibrates
  boundary/out-of-scope confidence, deduplicates by SHA-256 and version precedence,
  materializes idempotently with a rollback ledger, and emits /app/output/result.json cleanly.
---

# Literature & Material Auto-Classifier (`challenge-666fefb0`)

Organize heterogeneous research libraries (PDFs, preprints, supplements, datasets, notes) into deterministic, reversible directories grounded in actual files.
Work under `/app/work`, deliver `/app/output/result.json` (preserving `case_id` and `output_contract`), and never fabricate authors, years, DOIs, or Zotero state.

## Core Guarantees
1. **Materialize & Rollback**: Copy active files to `/app/work/classified_library/{category}/{doc_type}/{year}/{canonical_filename}`, verify SHA-256 (`hash_verified: true`), and log `operations_log[]` + `rollback_plan[]`.
2. **Taxonomy & Provenance**: Parse flat and hierarchical (`parent/child`) taxonomies; enforce `single_label` vs `multi_label` mode; apply word-boundary + negation-safe matching (`tem`, `sem`, `cv`, `ai`); record `keyword_evidence[]`; quarantine `out_of_scope` or ties (`margin < 0.15`).
3. **SHA-256 Dedup & Versioning**: Archive byte-identical copies under `_duplicates_archive/` and link logical versions (`published` > `revised` > `preprint` > `supplementary` > `draft`, incl. `正式版`/`预印本`/`修订版`) without overwriting.
4. **Honest Anomalies**: Detect zero-byte, corrupt JSON/PDF, unreadable permissions, and scanned-no-text PDFs in `unhandled_or_anomalous_files[]`. Fallback to `{DocType}-undated-{CleanStem}` when metadata is absent.

## 4-Step Workflow

### Step 1 — Scan Batch, Score Taxonomy & Materialize
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/classify_and_organize.py \
  --materialize-dir /app/work/classified_library \
  --out /app/work/classification_analysis.json \
  --md-out /app/work/classification_report.md
```
Verify `classification_summary` conservation (`total_input_files == classified_active_count + duplicate_archived_count + unhandled_or_anomalous_count`), `controlled_tags[]` (`<= 6`), `keyword_evidence[]`, and `version_groups[]`.

### Step 2 — Review Anomalies & Ambiguous Boundaries
Consult [classification-playbook.md](references/classification-playbook.md) and [controlled-tag-vocab.json](references/controlled-tag-vocab.json):

| Situation | Required Handling | Strictly Forbidden |
| --- | --- | --- |
| Clean batch (`unhandled == 0`, no `uncategorized`) | Keep `status="success"` with verified SHA-256 | Over-marking `partial` |
| Missing author / year / DOI | Fallback `{DocType}-undated-{CleanStem}` | Inventing author/year/DOI |
| Multi-topic tie (`margin < 0.15`) | Quarantine (`needs_human_confirmation: true`); keep `competing_categories[]` in `single_label` | Hiding ambiguity or double-copying |
| Out-of-scope / zero hits | Assign `uncategorized` + `boundary_status="out_of_scope"` | Forcing unrelated category |
| Preprint vs published | Group in `version_groups[]` (`published` primary) | Overwriting older versions |
| Corrupt / zero-byte / scan PDF | Log in `unhandled_or_anomalous_files[]` (`partial`) | Silently skipping or fake OCR |

### Step 3 — Assemble `/app/output/result.json` & Report
Synthesize `/app/output/result.json` directly from your verified reasoning and `classification_analysis.json`.
Pass `--emit-result` in Step 1 only as an initial draft to refine; never overwrite agent reasoning.
Ensure exact `case_id`, calibrated `status`, `status_reason`, `result`, grounded `evidence[]`, `uncertainties[]`, and all `output_contract` paths/fields.
See [output-schema.json](references/output-schema.json).

### Step 4 — Non-Deadlocking Diagnostic Validation
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_classification_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- `critical_errors` (`exit 1`): missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing required `output_contract` path, or `TODO`/`TBD`/`FIXME`.
- `warnings` (`exit 0`, advisory): conservation mismatch, missing `classification_basis`, invalid `sha256`, collision, `> 6` tags, empty `rollback_plan`, or ungrounded `verbatim_excerpt`.

## Naming, Precedence, Status Machine & References
- **Naming**: `{FirstAuthor}-{Year}-{ShortTitle}.{ext}` (fallback `{DocType}-{YearOrUndated}-{CleanStem}.{ext}`; collision `_{sha256[:8]}`).
- **Weights**: `title` (`3.0`) > `metadata/tags` (`2.5`) > `rel_path` (`1.5`) > `body_text` (`1.0`); tie-break by score, strong hits, taxonomy order, lexical category.
- **Status Enum**: `success` (clean solvable batch) | `partial` (anomalous/unhandled or `uncategorized`) | `cannot_determine` (empty) | `failed` (unreadable dir).
- **Zero Fabrication**: Never claim live Zotero cloud sync or invent PDF text.
- **References**:
  - [classification-playbook.md](references/classification-playbook.md)
  - [controlled-tag-vocab.json](references/controlled-tag-vocab.json)
  - [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
