# Synthetic Walkthrough — Multi-Document Comparison (`challenge-95061011`)

> **Note**: All inputs and outputs below are **100% synthetic** for interface demonstration only.

## 1. Synthetic Input Corpus

`/input/` contains:
- `case.json` (`case_id: "SYN-COMP-DEMO"`)
- `comparison-workorder.json` requesting comparison across 3 synthetic catalyst papers (`doc_A.txt`, `doc_B.txt`, `doc_C.txt`):
  - `doc_A.txt` & `doc_B.txt`: both test **photocatalytic degradation** of **Rhodamine B** using **TiO2-Syn** (`% removal`, `60 min`, `0.5 g/L` budget) -> **comparable subset**.
  - `doc_C.txt`: tests **Methylene Blue** with **ZnO-Syn** using pseudo-first-order rate constant `min^-1` (`budget: 90 min`, catalyst dose `not_reported`) -> **noncomparable** (`pollutant`, `material`, `metric`, `units`, `budget`).

## 2. Execution Flow

```bash
python3 -B /skills/weekly-skill/scripts/inspect_corpus_workorder.py \
  --input-dir /input \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md

# Write /app/output/result.json keeping doc_A + doc_B in comparable_subsets
# while isolating doc_C in noncomparable_conditions and noting unreported dose.

python3 -B /skills/weekly-skill/scripts/validate_comparison_output.py \
  --case-json /input/case.json \
  --corpus-index /app/work/corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

See [synthetic_result_sample.json](synthetic_result_sample.json) for the validated output structure.
