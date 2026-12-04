# 论文复现与方法验证 | Paper Reproduction & Method Verifier (`challenge-da62e8d4`, V2)

Source-bound Harbor V2 skill for reproducible parameter reconciliation, safe candidate execution, tolerance verification, and discrepancy attribution.

## What's New in V2
- **Flexible Input Discovery**: `inspect_repro_workspace.py` and `validate_repro_output.py` auto-discover `/input`, `/app/input`, `./input`, or `cwd`, and tolerate missing `case.json` or varied filenames without crashing.
- **AST/Config Parameter Mismatch Scanner**: Automatically extracts assignments, function defaults, `argparse` defaults, and config keys from candidate scripts and builds `parameter_mismatch_matrix[]` against paper/case parameters.
- **`< 2s` Discrepancy Matrix & Contract Packager**: `check_repro_discrepancy.py` computes exact `abs_diff`, `rel_diff`, and `within_tolerance`, maps failed metrics to `discrepancy_attributions[]`, and writes `/app/output/result.json` honoring live `output_contract` fields and `case_id`.
- **Non-Deadlocking Validator**: `validate_repro_output.py` separates `critical_errors` (exit 1 only on missing/invalid `result.json`, empty deliverable, `case_id` mismatch when present, missing `output_contract` fields/files, or placeholders) from advisory `warnings[]` (exit 0).

## Package Structure
```text
challenge-da62e8d4/
├── SKILL.md
├── README.md
├── GITHUB_URL.txt
├── scripts/
│   ├── inspect_repro_workspace.py
│   ├── check_repro_discrepancy.py
│   └── validate_repro_output.py
├── references/
│   ├── config-schema.json
│   ├── discrepancy-taxonomy.json
│   ├── output-schema.json
│   └── repro-verification-playbook.md
├── examples/
│   ├── synthetic_result_sample.json
│   └── synthetic_walkthrough.md
└── tests/
    └── test_repro_skill.py
```

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_repro_skill.py
```

## Limitations
- Candidate execution defaults to a 15s timeout per Python script (`--no-exec` to skip).
- Does not fabricate missing author repositories, external datasets, physical lab verification, or full PMLB benchmark runs.
