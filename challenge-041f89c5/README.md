# 科研选题与创新性评估 | Research Topic, Novelty & Feasibility Evaluator (`challenge-041f89c5`, V2)

Source-bound Harbor V2 skill for decomposing research topics into falsifiable questions, building comparable prior-work matrices, scoring novelty vs. feasibility vs. risk, and flagging unverified assumptions honestly.

## What's New in V2
- **Flexible Input Discovery**: Auto-discovers `/input`, `/app/input`, `./input` (never scanning `Path.cwd()` recursively) and tolerates missing `case.json`.
- **`< 2s` Novelty-vs-Feasibility-vs-Risk Rubric Scorer**: `score_topic_rubric.py` computes quantitative rubric scores (`novelty_score`, `feasibility_score`, `risk_score`, `overall_recommendation`), builds `prior_work_matrix`, and writes `/app/output/result.json` honoring live `output_contract`.
- **Non-Deadlocking Validator**: `validate_topic_output.py` separates hard `critical_errors` from advisory `warnings[]` (exit 0) for fast, clean termination.

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_topic_skill.py
```

## Limitations
- Novelty judgments are strictly bounded to `local_bounded_sources`; does not claim global novelty across unindexed external databases.
