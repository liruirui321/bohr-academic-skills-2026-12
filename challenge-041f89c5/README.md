# 科研选题与创新性评估 | Research Topic, Novelty & Feasibility Evaluator (`challenge-041f89c5`)

Zero-dependency (Python 3.9+ stdlib) skill for falsifiable research topic decomposition, prior-work comparability auditing, 4-axis novelty vs. feasibility vs. impact scoring, paraphrase overclaim detection, counter-evidence preservation, and non-deadlocking contract packaging.

## Scope & Zero-Dependency Design
- **Stdlib-only**: `audit_topic_proposal.py`, `score_topic_rubric.py`, and `validate_topic_output.py` require only Python 3.9+ standard library (`pdftotext` probed opportunistically if PDFs exist).
- **Resilient Path Discovery**: All CLI scripts accept `--input-dir` and `--case-json` optionally and fall back cleanly across `[explicit, /input, /app/input, ./input, ./materials, .]` without crashing when `/input` or `case.json` is absent.
- **Bounded Local Corpus**: Novelty judgments are strictly bounded to `local_bounded_sources` (`global_novelty_claim` prohibited).

## Quick CLI Usage
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/audit_topic_proposal.py --input-dir ./input --out ./work/topic_audit.json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/score_topic_rubric.py --audit-json ./work/topic_audit.json --out ./work/topic_rubric.json --build-result --out-dir ./output
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_topic_output.py --audit-json ./work/topic_audit.json --out-dir ./output
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/
```

## Failure-Mode Self-Checks vs. Baseline
| Failure Mode | Baseline Gap | Guardrail Implemented |
| --- | --- | --- |
| Paraphrase overclaim | Exact substring match missed reworded prior work (`max_sim=0`) | N-gram + stem + concept `competitor_overlap_analysis` caps `novelty_score` when `overclaim_guard_triggered=True` |
| Dataset mismatch blind spot | Checked only `task` & `metric`, marking different datasets comparable | `prior_work_matrix` flags dataset mismatches as `partially_comparable` |
| Dropped counter-evidence / `Prior-B` | Only flagged comparability mismatches | Preserves cross-work contradictions (`PW-102` vs `PW-103`) and negative findings in `conflicting_evidence[]` |
| Generic falsification & missing baseline | Ignored `case.json` / `proposal.md` thresholds | Extracts real numeric thresholds and applies explicit `baseline_fallback_rule` when omitted |
| Acronym conflation (`EIS`) | Unscoped acronym guessing | `acronym_isolation[]` records corpus-local definitions or marks unexpanded acronyms without guessing |
| Clean-case `partial` bloat | Emitted `uncertainties[]` unconditionally | Clean verified cases emit `status="success", uncertainties=[]` symmetrically |
