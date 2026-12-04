# Synthetic Walkthrough (`challenge-2dd1f64c` v2.0 — Literature Screening & Smart Ranking)

> **Illustrative Only (Synthetic Fixture)**: All candidate papers, scores, preprint pairs, and fixture opinions below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-SCR-V2"`, screening criteria (`include_terms: ["electrochemical", "faradaic efficiency"]`, `exclude_study_types: ["narrative review"]`, `year_min: 2020`), plus multi-format exports (`.json` + `.bib` + `.csv`) yielding 4 raw candidate records -> 3 unique studies:
  1. Published journal + arXiv preprint pair merged into `preprint_published_pair` (published version kept as primary).
  2. Conflicting-opinion fixture escalated to `maybe` (`escalate_human_review: true`).
  3. Title-only bait narrative review flagged (`title_only_bait_risk: "high"`, `study_design: "review_or_meta"`) and excluded.

## 2. Commands (Auto-Discovery Enabled)
```bash
python3 -B /skills/weekly-skill/scripts/screen_and_rank_papers.py \
  --out /app/work/screening_analysis.json \
  --md-out /app/work/screening_report.md \
  --emit-result

python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --out /app/work/validation_report.json
```
