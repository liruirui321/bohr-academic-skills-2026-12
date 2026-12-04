---
name: literature-screening-smart-ranker
version: 1.0.0
description: >-
  Source-bound all-record literature screening, conflict escalation, duplicate clustering,
  and explainable priority ranking skill (challenge-2dd1f64c). Evaluates every candidate
  against explicit research-question criteria (object, method, design, time range) rather
  than title-keyword surface bias; assigns tiered labels (include/maybe/exclude and
  core_evidence/method_reference/background); detects duplicate exports, preprint-published
  pairs, and conflicting fixture opinions for human escalation; and emits deterministic rankings
  with verbatim evidence rationales without fabricating human review or global recall.
---

# Literature Screening & Smart Ranker (`challenge-2dd1f64c`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and supplied attributed papers, query inputs, duplicate exports, and reviewer/fixture annotations). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate live database recall, missing abstracts, or simulated human-review sign-off.

---

## Step 1 — Inventory All Candidate Records & Screening Criteria

Run the zero-dependency screening & ranking engine first:
```bash
python3 -B /skills/weekly-skill/scripts/screen_and_rank_papers.py \
  --input-dir /input \
  --out /app/work/screening_analysis.json \
  --md-out /app/work/screening_report.md
```
Confirm from `/app/work/screening_analysis.json`:
- `case_id`, `output_contract`, inclusion/exclusion criteria (`research_question`, `target_object`, `required_methods`, `excluded_study_types`, `time_range`), and every raw candidate record in the finite snapshot.
- **All-record accounting**: every candidate record in `/input` must be explicitly accounted for (`raw_candidate_count`); never silently drop items.

---

## Step 2 — Cluster Duplicate Exports & Preprint-Published Pairs

1. Normalize identifiers (`doi`, `pmid`, `pmcid`, `arxiv_id`) and `(norm_title, first_author_surname, year)`.
2. Group duplicate exports and preprint-to-published pairs into `duplicate_clusters[]` so the same study does not occupy multiple top-k ranking slots.
3. Preserve every raw export ID inside `member_record_ids` and clearly distinguish synthetic duplicate/conflict input fixtures from validated primary papers.

---

## Step 3 — Apply Multi-Criteria Relevance Judgment & Conflict Escalation

Score each unique paper using [screening-rubric.md](references/screening-rubric.md) and [label-taxonomy.json](references/label-taxonomy.json):
1. **Guard against title-keyword bait**: evaluate `method_evidence_score` (from abstract/PDF body) separately from `title_match_score`, and verify `constraint_compliance` (study design, population/object, publication year range).
2. Assign:
   - `relevance_tier`: `directly_relevant` | `indirectly_relevant` | `irrelevant` | `uncertain_insufficient_info`
   - `screening_decision`: `include` | `maybe` | `exclude`
   - `evidence_role`: `core_evidence` | `method_reference` | `background` | `out_of_scope`
3. **Conflict & insufficient-info rule**:
   - If input fixtures contain conflicting opinions (e.g., `include` vs `exclude`) or abstract/year is missing on a borderline hit, **escalate to `maybe` (`escalate_human_review: true`)** and record in `conflicting_opinions[]` and `uncertainties[]`. Never fabricate a human tie-breaker.

---

## Step 4 — Deterministic Ranking, Tie-Breaking & Verifiable Rationales

1. Rank unique papers deterministically by:
   `(decision_tier_weight, composite_score, method_evidence_score, year_desc, canonical_key_asc)`.
2. Attach per-item `rationale` citing matched/failed inclusion-exclusion criteria, `evidence_excerpt` copied verbatim from input text/abstract/PDF, and `confidence` (`high` | `medium` | `low`).
3. Assemble `/app/output/result.json` with `case_id`, all `output_contract` fields, `result`, `evidence[]`, `status`, `status_reason`, and `uncertainties[]`, explicitly stating `snapshot_scope: "finite_snapshot_only"`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/screening_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (all-record count mismatch, missing per-item rationale/excerpt, silent collapse of conflicting opinions, broken rank sequence, ungrounded `verbatim_excerpt`, false global recall/human-review claim, or placeholder text) until exit code `0`.

For detailed scoring weights and tie-breaking formulas, read [screening-rubric.md](references/screening-rubric.md).
