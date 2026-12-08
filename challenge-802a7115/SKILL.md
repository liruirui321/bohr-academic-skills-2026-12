---
name: cross-language-literature-search
version: 2.1.0
description: >-
  Source-bound cross-language scientific literature search, multilingual script/language
  detection (CJK, Cyrillic, Arabic, Romance, Latin), false-cognate & query-drift auditing,
  homonym & differing-DOI-guarded cross-script deduplication, and regional database honesty
  (CNKI/J-STAGE/SciELO/Crossref/EuropePMC) for challenge-802a7115. Resiliently discovers
  [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .].
---

# Cross-Language Literature Search & View Alignment (`challenge-802a7115`)

Audit local multilingual inputs (`case.json`, `task.md`, `.json`/`.jsonl`/`.csv`/`.tsv`/`.ris`/`.bib`/`.pdf` from Crossref/EuropePMC/CNKI/J-STAGE/SciELO). Work under `/app/work`, deliver `/app/output/result.json` with zero unrequested sidecars, and never fabricate live coverage, unseen languages, or unverified full-text claims.

---

## Step 1 — Auto-Discover Inputs & Inventory Scripts/Languages (`< 2s`)

Run the zero-dependency analyzer (auto-discovers `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty/hidden-only directories; emits symmetric `result.json` with `--emit-result`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_crosslingual.py \
  --out /app/work/crosslingual_analysis.json \
  --md-out /app/work/crosslingual_report.md \
  --emit-result --out-dir /app/output
```
Verify in `/app/work/crosslingual_analysis.json`:
- `pdf_previews` (`needs_ocr`), `regional_database_coverage` (`CNKI`, `J-STAGE`, `SciELO`, `Crossref`, `EuropePMC` marked `local_offline_snapshot_only`; flag `missing_requested_database` if declared targets lack local payloads).
- `boundary_declaration` (`live_remote_coverage: "not_checked_offline"`, `unseen_language_claim: false`, `new_study_claim: false`).
- Keep `metadata_language` separate from `body_language`, and preserve `title_original`, `title_en_normalized`, and `original_script` (CJK, Cyrillic, Arabic, Romance, Latin).

---

## Step 2 — Multilingual Terminology, Query-Drift & False-Cognate Auditing

1. Inspect `term_alignment_table[]` and `cross_language_queries[]`:
   - Separate discipline-controlled equivalents (`细胞焦亡` <-> `pyroptosis` <-> `пироптоз`) from false cognates (`Gift` poison, `aktuell`/`actuel`/`atual` current, `contrôle`, `eventualmente`) and literal calques (`"cell scorched death"`, `"iron death"`).
   - Flag high-risk lexical traps as `mistranslation_risk_flagged` with `back_translation` and `literal_trap_warning`.
   - Surface `query_drift` or `unmatched_term` in `uncertainties[]`.

---

## Step 3 — Cross-Script Deduplication, Homonym Safety & Language Bias

1. Classify every view in `view_inventory[]` per [view-taxonomy.json](references/view-taxonomy.json) (`original_body`, `publisher_full_translation`, `english_abstract_only`, `*_abstract_only`, `bilingual_edition`, `exact_duplicate`, `unknown_view`).
2. Deduplicate into `canonical_works[]` via `work_id`, `translation_of`, normalized DOI, and cross-script/transliterated title or author+year+concept (`unique_work_count <= raw_view_count - exact_duplicate_count`).
3. **Homonym & differing-DOI guards**: never merge incompatible first-author homonyms (`Wang, Li` vs `Wang, Lei`) or differing-DOI same-language original works.
4. Report `language_coverage_summary[]` and `language_bias_analysis`; flag `language_bias_gap` when non-English works shift English-only conclusions.

---

## Step 4 — Bilingual Provenance, Symmetric Output & Validation

1. Align `question_alignments[]` (`matched_work_ids[]` vs `abstract_only_work_ids[]`); never cite `*_abstract_only` as `full_body` proof. Quote verbatim bilingual excerpts preserving original script.
2. Enforce symmetric top-level keys (`case_id`, `status`, `status_reason`, `result`, `evidence`, `uncertainties`) per [output-schema.json](references/output-schema.json); never leak `output_contract` path specs (`result.json`/`result_json`) as top-level keys, and emit zero unrequested sidecars in `/app/output`.
3. Clean solvable cases emit `status="success", uncertainties=[]`; trap cases emit `status="partial"` with verbatim `evidence[]` and concrete `uncertainties[]`.
4. Validate deterministically until exit `0` (supports auto-discovery without hardcoded `/input` flags):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_crosslingual_output.py \
  --analysis-json /app/work/crosslingual_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit `1`**: Fatal contract/conservation/abstract-only/path-leak/grounding error — fix and re-run. **Exit `0` with `warnings[]`**: Advisory hints only.
- Reference: [crosslingual-playbook.md](references/crosslingual-playbook.md), [config-schema.json](references/config-schema.json), [view-taxonomy.json](references/view-taxonomy.json).
