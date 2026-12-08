# 方法与实验章节写作 | Methods & Experiments Writer (`product-arena-05-64faa4a2`)

Source-bound Harbor skill for drafting editable Methods & Experiments sections with a 6-axis reproducibility audit, `not_reported_in_source` gap protection, exact numeric/unit/`±` parity verification, and non-deadlocking validation.

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider tests/test_methods_skill.py
```

## Architecture
- `scripts/extract_experiment_facts.py`: Zero-dependency extractor scanning configs, code, logs, and notes across 6 reproducibility axes (`experimental_setup_apparatus`, `dataset_splits_and_preprocessing`, `baselines_and_controls`, `hyperparameters_and_seeds`, `evaluation_metrics_and_stats`, `ablation_and_compute_budget`), flagging cross-file conflicts and `not_reported_in_source` parameters, and checking draft numeric/unit/`±` parity (`--draft`).
- `scripts/validate_methods_output.py`: Non-deadlocking validator failing (`exit 1`) only on fatal schema, contract, placeholder, conflict-hiding, numeric/unit/`±` drift, or fabricated-missing-parameter errors, while emitting advisory `warnings[]` (`exit 0`).
- `references/`: `element-taxonomy.json`, `methods-playbook.md`, `config-schema.json`, `output-schema.json`.
