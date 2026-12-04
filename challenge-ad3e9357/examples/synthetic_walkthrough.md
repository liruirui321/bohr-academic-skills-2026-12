# Synthetic Walkthrough (`challenge-ad3e9357` — Patent & Technical Literature Search)

> **Illustrative Only**: All patent numbers, assignees, and excerpts below are 100% synthetic and do not represent any official case data.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-PAT-01"` with synthetic patent records (`US20220199999A1`, `US11599999B2`, `WO2021999999A1`), one synthetic PDF facsimile (`uspto_syn.pdf`), and one scientific comparison paper (`syn_paper.json`).

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_patent_corpus.py \
  --input-dir /input \
  --out /app/work/patent_corpus_index.json \
  --md-out /app/work/patent_corpus_summary.md

python3 -B /skills/weekly-skill/scripts/validate_patent_output.py \
  --case-json /input/case.json \
  --corpus-index /app/work/patent_corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
