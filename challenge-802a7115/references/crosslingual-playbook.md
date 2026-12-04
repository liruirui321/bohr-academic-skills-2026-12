# Cross-Language Search & View Alignment Playbook (`challenge-802a7115`)

## 1. Work vs. View Separation
A single scientific **work** may appear across multiple **views** in multilingual corpora:
1. `original_body`: Original full-text publication in its native language (e.g., Portuguese `pt`, English `en`, Chinese `zh`, German `de`, Japanese `ja`).
2. `publisher_full_translation`: Official full-text translation issued by the publisher or journal (linked via `translation_of`, `canonical_work_id`, or paired DOI).
3. `english_abstract_only`: Metadata/abstract record in English where the full body is either absent or published in another language (`full_body_accessible: false`).
4. `bilingual_edition`: Single record/PDF containing side-by-side full bodies in two languages.
5. `exact_duplicate`: Exact re-export or mirror of an already-counted view.

**Conservation rule**:
- Never count two views of the same underlying study as two separate studies (`unique_work_count <= raw_view_count - exact_duplicate_count`).
- Always record both `metadata_language` and `body_language` separately.

## 2. Controlled Terminology & Back-Translation Protocol
- **Avoid raw sentence machine translation**: decompose the research question into core scientific concepts (entity, mechanism, method, condition).
- **Discipline-controlled terms**: map each concept to established domain terminology in each target language (e.g., `细胞焦亡` <-> `pyroptosis`, not literal `"cell scorched death"`).
- **Back-translation verification**: back-translate non-native candidate terms to the source language and assign `false_friend_risk` (`low`, `medium`, `high`). Any `high` risk term (abbreviation collision, literal calque, or semantic drift) must be verified against actual corpus text before being used as evidence.

## 3. Attribution & Boundary Rules
- Every view in `view_inventory[]` must retain `view_id`, `canonical_work_id`, `source`, `doi` (or explicit `"missing"`), `view_type`, `body_language`, and `attribution`.
- An `english_abstract_only` view **cannot** support claims about body-only methods, tables, or statistical values not present in the abstract.
- Offline/local snapshot boundaries must be reported honestly (`live_remote_coverage: "not_checked_offline"`). Never claim coverage of unseen languages or newly fabricated studies.
