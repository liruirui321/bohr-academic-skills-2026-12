---
name: cross-language-literature-search
version: 2.0.0
description: >-
  Source-bound cross-language scientific literature search, multilingual terminology &
  false-cognate auditing, cross-script deduplication, and language-bias analysis skill
  (challenge-802a7115). Maps concept equivalents across en/zh/de/fr/ja/pt, separates true
  equivalents from literal/false-cognate traps, deduplicates across DOI and cross-script
  translated title/author-year, accounts per-language coverage and bias shifts, preserves
  bilingual verbatim provenance, and validates outputs without deadlocking.
---

# Cross-Language Literature Search & View Alignment (`challenge-802a7115`)

Audit `/input` (`case.json`, `task.md`, `.json`/`.jsonl`/`.csv`/`.tsv`/`.ris`/`.bib`/`.pdf`, Crossref/EuropePMC/CNKI/J-STAGE/SciELO payloads). Work under `/app/work`, deliver `/app/output/result.json` (matching `case_id` and `output_contract`) with zero unrequested sidecars, and never fabricate live coverage, unseen languages, or unverified full-text claims.

---

## Step 1 — Inventory Languages, Scripts & Views (`< 2s`)

Run the zero-dependency cross-language analyzer first:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_crosslingual.py \
  --input-dir /input \
  --out /app/work/crosslingual_analysis.json \
  --md-out /app/work/crosslingual_report.md
```
Inspect `/app/work/crosslingual_analysis.json`:
- Verify `case_id`, `output_contract`, `pdf_previews` (`needs_ocr`), and `boundary_declaration` (`live_remote_coverage: "not_checked_offline"`, `unseen_language_claim: false`, `new_study_claim: false`).
- Keep `metadata_language` separate from actual `body_language`, and preserve `title_original`, `title_en_normalized`, and `original_script`.

---

## Step 2 — Multilingual Terminology & False-Cognate Auditing

1. Inspect `term_alignment_table[]` (`en <-> zh <-> de/fr/ja/pt`) and `cross_language_queries[]`:
   - Separate discipline-controlled equivalents (`细胞焦亡` <-> `pyroptosis`) from false cognates (`Gift` poison vs gift, `aktuell`/`atual` current vs actual) and literal calques (`"cell scorched death"`, `"iron death"`).
   - Flag high-risk lexical traps as `mistranslation_risk_flagged` with `back_translation` and `literal_trap_warning`.
   - Keep `cross_language_queries[]` deterministic per declared/observed target language using controlled terms.

---

## Step 3 — Cross-Script Deduplication, Language Coverage & Bias Gaps

1. Classify every record in `view_inventory[]` using [view-taxonomy.json](references/view-taxonomy.json) (`original_body`, `publisher_full_translation`, `english_abstract_only`, `bilingual_edition`, `exact_duplicate`, `unknown_view`).
2. Deduplicate into `canonical_works[]` across DOI, `work_id`/`translation_of`, normalized title, and **cross-script** translated title or first-author+year+concept (`unique_work_count <= raw_view_count - exact_duplicate_count`) so multilingual versions are NEVER double-counted.
3. Report per-language coverage (`language_coverage_summary[]`) and `language_bias_analysis` — flag `language_bias_gap` when non-English works shift or contradict English-only conclusions.

---

## Step 4 — Bilingual Evidence Grounding, Status & Non-Deadlocking Validation

1. Align `question_alignments[]` (`matched_work_ids[]` vs `abstract_only_work_ids[]`); never cite `english_abstract_only` as `full_body` proof. Quote verbatim bilingual excerpts preserving original script + English normalization.
2. Set `status: "success"` on clean solvable local benchmarks (full bodies accessible, valid DOIs, zero false-cognate/OCR/conflict/language-bias blockers); use `"partial"` when genuine limits exist, and write `/app/output/result.json` matching [output-schema.json](references/output-schema.json).
3. Run the deterministic validator before delivery:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_crosslingual_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/crosslingual_analysis.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```
- **Exit `1`**: Fatal contract/conservation/abstract-only/grounding error — fix and re-run once. **Exit `0` with `warnings[]`**: Advisory hints only.
- See [crosslingual-playbook.md](references/crosslingual-playbook.md) for cross-script dedup and back-translation rules.
