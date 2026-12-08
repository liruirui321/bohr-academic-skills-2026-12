# Cross-Language Search & View Alignment Playbook (`challenge-802a7115`)

## 1. Cross-Script Work vs. View Deduplication
A single scientific **work** may appear across multiple **views** and scripts (`en`, `zh`, `ja`, `de`, `fr`, `pt`, `es`):
1. `original_body`, `publisher_full_translation`, `bilingual_edition`, `english_abstract_only`, `exact_duplicate`, `unknown_view`.
2. **Cross-script deduplication tiers**:
   - Tier 1: `work_id`/`canonical_work_id` or `translation_of` DOI link.
   - Tier 2: Normalized DOI match (with collision guard if same-language titles have Jaccard `< 0.35`).
   - Tier 3: Normalized original or English-normalized title (`title_en_normalized`) Jaccard `>= 0.85`.
   - Tier 4: Normalized first-author surname + publication year + (`translated_title` Jaccard `>= 0.60` or shared multilingual concepts `>= 2`).
   - Never double-count the same paper indexed in both English and Chinese/Japanese/German/Portuguese!

## 2. Controlled Multilingual Terminology & False-Cognate Traps
- Map domain concepts across `en <-> zh <-> de/fr/ja/pt` (`细胞焦亡` <-> `pyroptosis` <-> `パイロトーシス` <-> `Pyroptose` <-> `piroptose`).
- Distinguish true concept equivalents from **false cognates / literal calques**:
  - German `Gift` = poison/toxin (NOT English `"gift"`), `aktuell`/`actuel`/`atual` = current (NOT `"actual"`), `contrôle` = monitoring/inspection.
  - Literal calques `"cell scorched death"` (`细胞焦亡` -> `pyroptosis`) and `"iron death"` (`铁死亡` -> `ferroptosis`).
- Flag high-risk lexical traps as `mistranslation_risk_flagged` with `literal_trap_warning`.

## 3. Per-Language Coverage & Language-Bias Gap Warnings
- Report `language_coverage_summary[]` (`raw_view_count`, `unique_work_count`, `full_body_work_count`, `abstract_only_work_count`, `share_of_unique_works`).
- Report `language_bias_analysis`: quantify `english_only_recall_rate` and raise an explicit `language_bias_gap` warning whenever non-English studies introduce differing or contradictory outcome directions (`conclusion_shift_detected: true`).
- Preserve verbatim bilingual provenance (`title_original`, `title_en_normalized`, `original_script`) and never cite `english_abstract_only` as full-body proof.
