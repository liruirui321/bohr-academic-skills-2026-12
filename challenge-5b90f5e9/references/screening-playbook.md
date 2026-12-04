# Systematic Search & Screening Playbook (`challenge-5b90f5e9`)

## 1. PRISMA Flow Conservation
Every systematic screening run must balance end-to-end without silent drops:
- `raw_record_count - duplicate_removed_count == deduplicated_count`
- `included_count + excluded_count + uncertain_count == deduplicated_count`

## 2. Deduplication Rules
- Tier 1: Exact normalized `doi`, `pmid`, `pmcid`, or `arxiv_id`, gated by title similarity (`>= 0.55`) to prevent identifier-collision false merges.
- Tier 2: Normalized title (`Jaccard >= 0.88`) with compatible first-author surname and publication year (`|y1 - y2| <= 1`), supporting preprint-to-journal consolidation when explicitly flagged or matching.
- Log every merge in `deduplication_log[]` with `kept_record_id`, `merged_record_id`, and `merge_basis`.

## 3. All-Record Screening & Reason Codes
- Screen **all** deduplicated records under a single frozen `criteria_version`.
- Never use vague exclusion reasons like `"irrelevant"` or `"not needed"`. Every record requires an explicit `reason_code` from `screening-taxonomy.json` and a verbatim `supporting_excerpt` from its title, abstract, or extracted PDF text.
- Records lacking abstracts or sitting on inclusion boundaries must be routed to `uncertain_needs_human_review` and `human_confirmation_queue[]`.

## 4. Dual-Reviewer Conflict & Human-Confirmation Boundary
- Preserve both `reviewer_a` and `reviewer_b` decisions verbatim when provided.
- Never resolve conflicts by naive averaging or majority voting; classify `conflict_type` and state explicit `arbitration_rationale` or escalate to human review.
- Finite-snapshot cases cannot claim live database recall (`live_database_recall: "not_claimed_finite_snapshot"`) or fabricated human sign-off (`human_review_fabricated: false`).
