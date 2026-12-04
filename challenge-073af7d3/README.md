# 研究前沿与趋势分析 | Research Frontier & Trend Analyzer (`challenge-073af7d3`, V2)

Source-bound Harbor V2 skill for bibliographic deduplication, publication-stage provenance, small-sample inflection guarding, topic evolution vs. terminology drift analysis, and exclusion-backed research gap detection.

## What's New in V2
- **Flexible Input Discovery**: Auto-discovers `/input`, `/app/input`, `./input` (never scanning `Path.cwd()` recursively), parses JSON/CSV/TSV/BibTeX, and tolerates missing `case.json`.
- **Quantitative Frontier, Inflection & Emerging-Gap Detector**: Computes annual topic shares, YoY rates, `N < 5` fluctuation guards, early-vs-recent frontier concentration, multi-criteria representative scores, and a `topic × method` sparsity matrix for exclusion-backed gaps.
- **`< 2s` Contract Packager**: `build_trend_contract.py` writes `/app/output/result.json` dynamically honoring live `output_contract` fields and `case_id`.
- **Non-Deadlocking Validator**: `validate_trend_output.py` separates hard `critical_errors` from advisory `warnings[]` (exit 0).

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_trend_skill.py
```

## Limitations
- Bounded to supplied local bibliographic corpora (`local_bounded_sources`); never claims exhaustive global coverage.
