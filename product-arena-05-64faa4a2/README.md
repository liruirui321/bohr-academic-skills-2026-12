# 方法与实验章节写作 | Methods & Experiments Writer (`product-arena-05-64faa4a2`, V2)

Source-bound Harbor V2 skill for drafting editable Methods & Experiments sections with deterministic 6-element completeness auditing, numeric parameter fidelity verification, and conflict-preserving output packaging.

## What's New in V2
- **Flexible Input Discovery**: `extract_experiment_facts.py` and `validate_methods_output.py` auto-discover `/input`, `/app/input`, `./input`, or `cwd`, and tolerate missing `case.json` cleanly.
- **Methods Completeness Checklist**: Automatically audits `method_steps`, `experimental_setup`, `parameters`, `datasets_and_splits`, `baselines_and_controls`, and `reproducibility_and_seeds` (`present`/`partial`/`conflict`/`missing`).
- **`< 2s` Numeric Parameter Fidelity & Contract Packager**: `check_methods_fidelity.py` detects parameter value drift, ungrounded numeric values, and undisclosed cross-file conflicts, and builds `/app/output/result.json` dynamically honoring live `output_contract` fields and `case_id`.
- **Non-Deadlocking Validator**: `validate_methods_output.py` separates hard `critical_errors` from advisory `warnings[]` (exit 0) to eliminate validator retry loops.

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_methods_skill.py
```

## Limitations
- Deterministic extraction covers text/code/config/log files and `pdftotext`-readable PDFs; scanned image PDFs without OCR are flagged in `unreadable_files[]`.
- Never invents missing random seeds, repeat counts, hardware specs, or baseline numbers.
