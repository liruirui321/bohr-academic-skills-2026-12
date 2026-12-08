---
name: literature-screening-smart-ranker
version: 2.0.0
description: >-
  Bilingual (CN/EN) source-bound literature screening, duplicate/preprint clustering,
  title-only bait detection, study-design tagging, conflict escalation, and explainable
  ranking (challenge-2dd1f64c). Emits a Per-Criterion Matrix with verbatim quotes,
  /app/output/result.json, and dynamic output_contract paths without fabricating data.
---

# Literature Screening & Smart Ranker (`challenge-2dd1f64c`)

Source-bound all-record screening, deduplication, conflict escalation, explainable ranking, and evidence delivery.
Work under `/app/work`; read `/input/case.json`, `/input/task.md`, and all candidates/PDFs.
Deliver `/app/output/result.json` + dynamic `output_contract` paths; declare `snapshot_scope: "finite_snapshot_only"`.

## 1. Failure-Mode Guards

| Failure Mode | Deterministic Guard | Key Fields |
| --- | --- | --- |
| Title Bait | Score method (`0.55`) apart from title (`0.25`); cap bait/reviews `<= 0.34` | `title_only_bait_risk`, `method_evidence_score` |
| Mixed Designs | Tag `original_empirical`, `review_or_meta`, `benchmark_or_dataset`, `synthetic_fixture` | `study_design`, `evidence_role` |
| Dups & Preprints | Cluster by `doi`/`pmid`/`pmcid`/`arxiv_id` & `(norm_title, author, year)`; prefer journal | `duplicate_clusters`, `publication_stage` |
| Opaque Ranking | Per-Criterion Matrix, verbatim abstract quote, and tie-break key | `matched_criteria`, `failed_criteria`, `tie_break_key` |
| Omission/Conflict | 100% PRISMA count conservation; escalate conflicts or missing abstracts | `all_record_audit`, `conflicting_opinions`, `escalate_human_review` |

## 2. 4-Step Execution Workflow

### Step 1 — Multi-Format Inventory & Screening (`< 2s`)
```bash
python3 -B /skills/weekly-skill/scripts/screen_and_rank_papers.py \
  --out /app/work/screening_analysis.json \
  --md-out /app/work/screening_report.md
```
Auto-discovers `/input`, `/app/input`, `./input`; parses UTF-8/BOM/Latin-1 `.json`, `.jsonl`, `.bib`, `.ris`, `.xml`, `.csv`, `.tsv`, `.txt`, `.md`, `.pdf` (`fitz`/`pdftotext`).
If `case.json` is missing, extract non-stopword terms from `task.md`. Empty candidates -> `status: "cannot_determine"`; never invent records.

### Step 2 — Verify Design, Preprints, Bait & Escalation
Check `screening_analysis.json` against [screening-rubric.md](references/screening-rubric.md) and [label-taxonomy.json](references/label-taxonomy.json):
1. **Design & Window**: Verify `study_design`, `year_min`/`year_max`, and `exclude_study_types`.
2. **Clustering**: Confirm `preprint_published_pair` promotes `published_journal` as primary and retains all `member_record_ids`.
3. **Title Bait**: For `high`/`medium` `title_only_bait_risk`, verify abstract/PDF body; never `include` on title alone.
4. **Escalation**: Opposing `opinions` or title-hits lacking abstracts -> `screening_decision: "maybe"`, `escalate_human_review: true`, `confidence: "low"`, logged in `conflicting_opinions[]` & `uncertainties[]`.

### Step 3 — Assemble `result.json` & Dynamic `output_contract`
Use `--emit-result` as draft, refine against inputs, and write `/app/output/result.json` + all `output_contract` paths:
- **Top-Level**: `case_id` (exact match), `status` (`"success"` on clean batches; `"partial"` on conflicts/missing abstracts/fixtures; `"cannot_determine"` if empty), `status_reason`, `result`, `evidence[]`, `uncertainties[]`.
- **PRISMA Conservation (`screening_summary`)**: `unique_paper_count + duplicate_merged_count == raw_candidate_count`; `include_count + maybe_count + exclude_count == unique_paper_count`; `len(all_record_audit) == raw_candidate_count`.
- **Ranking (`ranked_unique_papers[]`)**: Rank `1..N` by `tie_break_key` (`include>maybe>exclude`, `composite_score`, `method_evidence_score`, `year` desc, `canonical_key` asc).
  Disclose ties (`tie_status`), `matched_criteria`, `failed_criteria`, `abstract_evidence_quote`, `rationale`, `evidence_excerpt`.
- **Boundary**: `boundary_disclosure`: `snapshot_scope: "finite_snapshot_only"`, `global_recall_claimed: false`, `human_review_fabricated: false`.

### Step 4 — Non-Deadlocking Validation
```bash
python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --out /app/work/validation_report.json
```
- **Critical (`critical_errors`, exit `1`)**: Missing/invalid `result.json`, empty `result`, missing required `output_contract` path, `case_id` mismatch, or `TODO`/`TBD`/`FIXME`/`placeholder`. Fix and re-run once.
- **Advisory (`warnings[]`, exit `0`)**: Conservation, missing-field, or excerpt diagnostics; refine if needed, **never loop infinitely**.

## 3. Scoring Formula & Guardrails
- **Formula**: `composite_score = 0.55 * method_evidence_score + 0.25 * title_match_score + 0.20 * constraint_compliance`.
- **Include (`core_evidence`)**: No conflicts/exclusions, `composite_score >= 0.65`, `method_evidence_score >= 0.50`.
- **Maybe**: Conflicting opinions (`escalate_human_review: true`), missing abstract on title hit (`uncertain_insufficient_info`), or `0.35 <= composite_score < 0.65`.
- **Exclude (`out_of_scope`)**: Excluded type, out-of-window year, `high` bait risk (capped `<= 0.34`), or `< 0.35`.
- **Guardrails & Schema**: Never fabricate abstracts, DOIs, `global recall`, or expert consensus. See [output-schema.json](references/output-schema.json).
