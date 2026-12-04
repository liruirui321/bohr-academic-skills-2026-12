# Synthetic End-to-End Walkthrough (Non-Spoiler Example)

> Note: All inputs and outputs below are 100% synthetic examples for interface demonstration only, not real competition cases.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id: "SYN-KG-001"`, `doi: "10.0000/syn.paper1"` (Paper 1 only).
- `/input/corpus-manifest.json`: binds `paper_1` (`primary-material.json`) and `paper_2` (`secondary-material.json`, `secondary-publisher.xml`).
- Notice `secondary-material.json` and `secondary-publisher.xml` share `source_id: "paper_2"` and do not count as two separate papers.

## 2. Execution Commands
```bash
python3 -B /skills/weekly-skill/scripts/inspect_corpus.py \
  --input-dir /input \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md

python3 -B /skills/weekly-skill/scripts/build_and_query_kg.py \
  --case-json /input/case.json \
  --corpus-json /app/work/corpus_index.json \
  --out-dir /app/output

python3 -B /skills/weekly-skill/scripts/validate_kg_output.py \
  --case-json /input/case.json \
  --corpus-json /app/work/corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

## 3. Expected Result Structure
See `examples/synthetic_result_sample.json` for a complete valid `result.json` featuring:
- Independent `documents[]` with isolated `doi`/`title`/`authors` and `has_pdf_pages: false`.
- Paper-scoped nodes & edges with `source_id`, `paragraph_id`, `assertion_origin`, and verbatim excerpts.
- Cross-paper `merge_decisions[]` (shared abstract concept `Differential Scanning Calorimetry (DSC)`) vs `non_merge_conflicts[]` (distinct polymer batches and temperatures kept unmerged).
- 3 executed `queries[]` with subgraphs, evidence refs, and `unconfirmed_or_missing`.
