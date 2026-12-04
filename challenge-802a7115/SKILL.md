---
name: cross-language-literature-search
version: 1.0.0
description: >-
  Source-bound cross-language scientific literature search, terminology alignment, and
  work/view deduplication skill (challenge-802a7115). Aligns bidirectional cross-language
  queries across multilingual corpora (e.g., Portuguese, English, Chinese, Japanese, German),
  distinguishes original bodies, publisher full translations, English-abstract-only records,
  and exact duplicates, preserves DOI/source/body-language attribution, verifies terminology
  via back-translation risk checks, and prevents fabricated live coverage or full-text claims.
---

# Cross-Language Literature Search & View Alignment (`challenge-802a7115`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied multilingual records, Crossref/EuropePMC/publisher payloads, or PDFs). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate live remote coverage, unseen languages, or unverified full-text content.

---

## Step 1 — Inventory Input Scope, Languages & Views

Run the zero-dependency cross-language analyzer first:
```bash
python3 -B /skills/weekly-skill/scripts/analyze_crosslingual.py \
  --input-dir /input \
  --out /app/work/crosslingual_analysis.json \
  --md-out /app/work/crosslingual_report.md
```
Confirm from `/app/work/crosslingual_analysis.json`:
- `case_id`, `output_contract`, research questions, and declared source/target languages in `case.json` and `task.md`.
- Every local file discovered (JSON, CSV/TSV, PDF previews via `pdftotext` when available).
- Exact separation between **metadata/abstract language** and **actual body language** (`body_language`). Never assume full-text language from a translated title or English abstract.

---

## Step 2 — Build Controlled Terminology & Back-Translation Table

1. Extract domain concepts from each research question and map them across declared languages into `term_alignment_table[]`:
   - `source_term`, `source_language`, `target_language`, `controlled_term` (discipline-standard phrasing, not literal machine translation), `synonyms_and_variants[]`, `back_translation`, and `false_friend_risk` (`low`, `medium`, `high`).
2. Flag high-risk lexical traps (false friends, polysemous abbreviations, literal word-for-word calques) and record `alignment_status` (`verified_in_corpus`, `variant_matched`, `unmatched_in_local_corpus`, `mistranslation_risk_flagged`).
3. Keep all query transformations deterministic and auditable—record exact per-language query strings in `cross_language_queries[]`.

---

## Step 3 — Classify Views & Deduplicate to Canonical Works

Never double-count translations or exact copies as independent studies:
1. Classify every retrieved/supplied record (`view_inventory[]`) into one of the canonical `view_type` enums defined in [view-taxonomy.json](references/view-taxonomy.json):
   - `original_body`: primary full-text work in its original publication language (e.g., Portuguese or English).
   - `publisher_full_translation`: authorized publisher full-text translation linked to a primary work.
   - `english_abstract_only`: English title/abstract record where full body is absent or in another language (`full_body_accessible: false`).
   - `bilingual_edition`: parallel-text publication containing two full language bodies.
   - `exact_duplicate`: identical work/view repeated across sources or exports.
2. Deduplicate views into canonical works (`canonical_works[]`) using normalized DOI, PMID, `work_id`/`translation_of`, or title+author+year matching.
3. Preserve arithmetic conservation:
   - `raw_view_count` = total input view records
   - `exact_duplicate_count` = views flagged `exact_duplicate`
   - `unique_work_count <= raw_view_count - exact_duplicate_count`
   - Every view in `view_inventory[]` must map to a `canonical_work_id` and preserve `source`, `doi` (or explicit `"missing"`), `body_language`, `view_type`, and `attribution`.

---

## Step 4 — Align Evidence & Enforce Cross-Language Boundaries

1. Match each research question (`question_alignments[]`) to canonical works and specific views, quoting `verbatim_excerpt` directly from the source record or extracted PDF text.
2. **Hard boundary rules**:
   - Do **not** cite an `english_abstract_only` view as proof of full-body experimental details absent from the abstract.
   - Do **not** claim live remote database coverage (`live_remote_coverage: "not_checked_offline"`), coverage of unseen languages outside input scope, or newly invented studies.
   - Explicitly record language mismatches, missing DOIs, translation divergences, and abstract-only limits inside `uncertainties[]`.
3. Write `/app/output/result.json` matching [output-schema.json](references/output-schema.json).

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_crosslingual_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/crosslingual_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (work/view conservation error, missing `body_language`/`view_type`/`attribution`, unverified `abstract_only` full-text claim, ungrounded `verbatim_excerpt`, false live/unseen-language claim, or placeholder text) until exit code `0`.

For detailed matching, back-translation audit, and deduplication rules, read [crosslingual-playbook.md](references/crosslingual-playbook.md).
