---
name: literature-screening-smart-ranker
version: 3.0.0
description: >-
  Bilingual (CN/EN) source-bound all-record literature screening, duplicate & preprint-published
  clustering, title-only bait detection, study-design classification, conflict escalation, and
  explainable ranking skill (challenge-2dd1f64c). Evaluates candidates against research criteria,
  outputs Per-Criterion Justification Matrix with verbatim quotes, and enforces strict schema/count
  checks without fabricating global recall or human review.
---

# 文献筛选与智能排序｜Literature Screening & Smart Ranker (`challenge-2dd1f64c` v3.0)

Read `/input/case.json`, `/input/task.md`, and all supplied candidate files/PDFs under `/app/work`, deliver `/app/output/result.json` plus dynamic `output_contract` paths, and strictly declare `snapshot_scope: "finite_snapshot_only"`.

---

## Step 1 — Deterministic Inventory & Multi-Format Screening (`< 2s`, 500s PDF cap)

```bash
python3 -B /skills/weekly-skill/scripts/screen_and_rank_papers.py \
  --out /app/work/screening_analysis.json \
  --md-out /app/work/screening_report.md
```
- Discovers `/input`, `/app/input`, `./input`; parses `.json/.jsonl/.bib/.ris/.xml/.csv/.tsv/.txt/.md` and `.pdf` (`fitz`/`pdftotext`, capped at 500s total wall-clock budget).
- Empty candidates -> `status: "cannot_determine"` + `uncertainties[]`; conflicting criteria (`year_min > year_max` or include/exclude overlap) -> log `criteria_conflict` in `uncertainties[]` and `status: "partial"`.

---

## Step 2 — Verify Design, Preprints, Bait Risk & Missing Fields

Compare `/app/work/screening_analysis.json` with [screening-rubric.md](references/screening-rubric.md) and [label-taxonomy.json](references/label-taxonomy.json):
1. **Design & Constraints**: Verify `study_design`, `exclude_study_types`, and time window. Missing `year` under an active `year_min`/`year_max` window CANNOT auto-`include`: route to `maybe` + `escalate_human_review: true` + `missing_year` uncertainty.
2. **Clustering**: Keep formal journal version as primary over preprint (`preprint_published_pair`) and preserve all `member_record_ids`.
3. **Bait Guard & Ties**: Cap `title_only_bait_risk: "high"` (`<= 0.34`) — never mark `include` on title match alone. Check `screening_summary.n_tied_scores`; if `> 5`, document score tie caveat in `uncertainties[]`.
4. **Conflict/Missing Abstract Escalation**: Any opposing opinions or missing abstract with title match -> `screening_decision: "maybe"`, `escalate_human_review: true`, `confidence: "low"`, logged in `conflicting_opinions[]` & `uncertainties[]`.

---

## Step 3 — Assemble `/app/output/result.json` & Dynamic Contract Deliverables

- Top-level keys (`output-schema.json`): `case_id`, `status` (`success | partial | cannot_determine | failed`; use `partial` for conflicts, missing metadata/abstracts, or synthetic fixtures), `status_reason`, `result`, `evidence[]`, `uncertainties[]`.
- `result`: `screening_summary` (with `n_tied_scores`, satisfying `unique + merged == raw` and `include + maybe + exclude == unique`), `ranked_unique_papers[]` (`rank` `1..N`, `tie_break_key`, `matched_criteria`, `failed_criteria`, `abstract_evidence_quote`, `evidence_excerpt`), `duplicate_clusters[]`, `conflicting_opinions[]`, `all_record_audit[]`, `boundary_disclosure`.
- Fulfill every extra path/field in `case.json` `output_contract`.

---

## Step 4 — Validation Gate (Exit `1` on Critical Errors)

```bash
python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --out /app/work/validation_report.json
```
- **Blocking `critical_errors` (exit `1`)**: missing/invalid `result.json`, empty deliverables or missing `output_contract` path, `case_id` mismatch, placeholders (`TODO/TBD`), count conservation mismatch (`unique + merged != raw` or `include + maybe + exclude != unique`), or `title_only_bait_risk == "high"` with `screening_decision == "include"`. Fix any critical error and re-run once.
- **Guardrails**: Never fabricate abstracts, DOIs, global recall, or human panel consensus; follow [screening-rubric.md](references/screening-rubric.md) and [output-schema.json](references/output-schema.json).
