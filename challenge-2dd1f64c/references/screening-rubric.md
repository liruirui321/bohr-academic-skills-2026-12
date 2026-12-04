# Literature Screening & Priority Ranking Rubric (`challenge-2dd1f64c` v2.0)

## 1. Anti-Title-Bias Composite Scoring
Each unique canonical paper is scored across three orthogonal signals (0.0 to 1.0):
- `method_evidence_score` (weight `0.55`): fraction of inclusion criteria / required methods matched in **abstract or full-text snippet**.
- `title_match_score` (weight `0.25`): fraction of target object/topic keywords matched in title.
- `constraint_compliance` (weight `0.20`): `1.0` if time window and study design constraints pass; `0.5` if year/design is missing; `0.0` if an explicit exclusion criterion is triggered.

Composite score:
`composite_score = 0.55 * method_evidence_score + 0.25 * title_match_score + 0.20 * constraint_compliance`

**Title-Only Bait Guard (`title_only_bait_risk`)**:
- `high`: title hits keywords (`title_match_score > 0`) while abstract/body has `method_evidence_score == 0.0`, or study design is `review_or_meta` / excluded type. Composite score is capped at `0.34`.
- `medium`: `title_match_score - method_evidence_score > 0.35` or abstract is missing on a title hit.
- `low`: title hit substantiated by `method_evidence_score >= 0.35`.
- `none`: no title keyword hit.

## 2. Preprint-vs-Published & Study-Design Rules
- **Publication Stage (`publication_stage`)**: `published_journal` | `preprint` | `unknown`. When clustering `preprint_published_pair`, the `published_journal` record is promoted as cluster primary and enriched with any missing abstract/year from cluster members.
- **Study Design (`study_design`)**: `original_empirical` | `review_or_meta` | `benchmark_or_dataset` | `synthetic_fixture`.

## 3. Decision Tier & Evidence Role Assignment
- **Conflict Escalation Rule (Highest Precedence)**: If input fixture opinions conflict (e.g., `include` and `exclude` on the same paper), force `screening_decision = "maybe"` and `escalate_human_review = true`.
- **Exclusion Rule**: If `constraint_compliance == 0.0` (e.g., out-of-window year or excluded study design), assign `screening_decision = "exclude"`, `relevance_tier = "irrelevant"`.
- **Inclusion Rule**: If `composite_score >= 0.65` and `method_evidence_score >= 0.50` and no conflict, assign `screening_decision = "include"`, `relevance_tier = "directly_relevant"`, `evidence_role = "core_evidence"`.
- **Borderline / Missing Abstract Rule**: If `0.35 <= composite_score < 0.65` or abstract is missing on a title hit, assign `screening_decision = "maybe"`, `relevance_tier = "indirectly_relevant"` or `"uncertain_insufficient_info"`, `evidence_role = "method_reference"` or `"background"`.
- **Low-Relevance Rule**: Otherwise assign `screening_decision = "exclude"`, `relevance_tier = "irrelevant"`, `evidence_role = "out_of_scope"`.

## 4. Per-Criterion Justification Matrix & Tie-Breaking
Every ranked paper includes:
- `matched_criteria`: list of satisfied abstract, title, and metadata criteria.
- `failed_criteria`: list of unmet, missing, or excluded criteria.
- `abstract_evidence_quote`: best verbatim sentence from abstract/body (empty string `""` if abstract is missing).
- `tie_break_key`: deterministic sort key (`prio`, `composite_score`, `method_evidence_score`, `year_desc`, `canonical_key`).

Sort unique papers by:
1. Decision priority: `include` (3) > `maybe` (2) > `exclude` (1)
2. `composite_score` descending
3. `method_evidence_score` descending
4. `year` descending (missing -> 0)
5. `canonical_key` ascending (lexicographic tie-breaker)
