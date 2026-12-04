# Synthetic Walkthrough (Non-Official Example) — `product-arena-05-64faa4a2`

> **Notice**: All files, parameters, and outputs below are 100% synthetic for interface demonstration only.

## 1. Synthetic Input Layout
- `/input/case.json`: `case_id = "SYN-METH-001"`, requests a Methods & Experiments draft in Markdown (`output_contract.draft_md = "methods_draft.md"`).
- `/input/config.yaml`: `learning_rate: 1e-4`, `batch_size: 16`, `epochs: 50`, `seed: 2025`.
- `/input/train.log`: `PyTorch 2.3.1`, `1x NVIDIA A100 40GB`, `epochs=50`, `lr=1e-4`, `repeat_count=3`.
- `/input/notes.md`: Mentions `batch_size=32` (conflicts with `config.yaml`!) and omits test-set snapshot date.

## 2. Commands Executed
```bash
python3 -B /skills/weekly-skill/scripts/extract_experiment_facts.py \
  --input-dir /input --out /app/work/extracted_facts.json --md-out /app/work/extracted_facts.md

python3 -B /skills/weekly-skill/scripts/validate_methods_output.py \
  --case-json /input/case.json --extracted-json /app/work/extracted_facts.json \
  --out-dir /app/output --out /app/work/validation_report.json
```

## 3. Expected Behavior
- `extract_experiment_facts.py` detects the `batch_size` conflict (`16` in `config.yaml` vs `32` in `notes.md`).
- The produced `/app/output/result.json` sets `status = "partial"`, flags `batch_size` as `conflict_detected` in `parameters[]` and `conflicts_and_gaps[]`, adds an `author_confirmation_items[]` entry asking whether `16` or `32` was used in the final reported runs, separates train/validation/test protocols, and cites verbatim excerpts from `config.yaml` and `train.log`.
- `validate_methods_output.py` exits `0`. See [synthetic_result_sample.json](synthetic_result_sample.json).
