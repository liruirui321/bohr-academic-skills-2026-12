# Synthetic Walkthrough (`challenge-c050aaed` — Reading Annotation & Knowledge Distillation)

> **Illustrative Only**: All annotations, page anchors, and knowledge links below are 100% synthetic and do not represent any official hidden test case.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id="SYN-ANN-01"`, containing 2 synthetic annotations (`ANN-1`: yellow highlight on `paper_v2.md` page 3; `ANN-2`: red handwritten OCR margin note on `scan_notes.txt` page 2 with `ocr_confidence=0.62`).
- Structured notes `NOTE-1` (`finding`) and `NOTE-2` (`open_doubt`) map back to `ANN-1` and `ANN-2`, linked via an explainable `contradicts` edge.

## 2. Commands
```bash
python3 -B /skills/weekly-skill/scripts/extract_and_link_annotations.py \
  --input-dir /input \
  --out /app/work/annotation_bundle.json \
  --md-out /app/work/annotation_report.md

python3 -B /skills/weekly-skill/scripts/validate_annotation_output.py \
  --case-json /input/case.json \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
