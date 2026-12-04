---
name: paper-reproduction-verifier
version: 1.0.0
description: >-
  Source-bound paper reproduction and numerical method verification skill (challenge-da62e8d4).
  Inventories paper sources, candidate implementations, datasets, and pre-registered tolerances;
  captures reproducible environment snapshots and artifact hashes; reconciles paper vs.
  appendix vs. code hyperparameters with explicit provenance tags; executes candidate methods
  safely under /app/work; audits metric deviations against pre-specified tolerances; and
  attributes discrepancies without fabricating missing repositories or full-benchmark claims.
---

# Paper Reproduction & Method Verifier (`challenge-da62e8d4`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, paper PDF/text, candidate numerical scripts, configs, and datasets). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate missing original author repositories, physical experiments, or unexecuted full-benchmark runs.

---

## Step 1 — Inventory Materials, Missing Artifacts & Environment Snapshot

Run the zero-dependency reproduction workspace inspector first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_repro_workspace.py \
  --input-dir /input \
  --out /app/work/repro_audit.json \
  --md-out /app/work/repro_report.md
```
Confirm from `/app/work/repro_audit.json`:
- `case_id`, `output_contract`, target paper metrics, and pre-registered tolerances (`abs_tol`, `rel_tol`).
- Exact file inventory with SHA-256 hashes, Python/OS runtime snapshot, and candidate numerical methods found under `/input`.
- Explicitly log any missing original datasets, missing author repositories, or synthetic organizer bounds in `missing_artifacts[]`—**never silently substitute or skip them**.

---

## Step 2 — Build Provenance-Tagged Hyperparameter Table

Align hyperparameters across Paper Main Text, Appendix/Supplement, and Candidate Code Defaults in `parameter_table[]`. Every parameter must specify:
- `name`, `paper_value`, `code_value`, `effective_value`
- `provenance`: strictly one of `explicit_in_paper`, `inferred_from_code`, `default_fallback`, or `conflict_unresolved`
- `source_locator` (file/page/section/line)

Never silently fall back to library defaults without tagging `default_fallback` and logging the impact.

---

## Step 3 — Execute Candidate Numerical Methods Safely Under `/app/work`

If `/input` provides executable candidate numerical implementations (e.g., two candidate solver/method scripts), run them in `/app/work` (with `--exec-candidates` or explicit recorded commands) while capturing:
- Exact command line, working directory, random seed(s), wall-clock runtime, exit code, and stdout/stderr logs.
- Distinguish clearly between **organizer-provided candidate/synthetic numerical trials** and **original author code / physical experiments / full PMLB runs**.

---

## Step 4 — Compare Metrics Against Pre-Registered Tolerances & Attribute Discrepancies

1. Populate `metric_comparisons[]` with `metric_name`, `candidate_id`, `target_value`, `observed_value`, `abs_diff = abs(observed - target)`, `rel_diff`, `abs_tol` / `rel_tol`, and `within_tolerance` (boolean strictly matching tolerance math).
2. Whenever `within_tolerance` is `false` (or two candidates diverge), emit an explicit entry in `discrepancy_attributions[]` using [discrepancy-taxonomy.json](references/discrepancy-taxonomy.json) (`hyperparameter_mismatch_or_default`, `environment_or_dependency_drift`, `data_split_or_preprocessing_diff`, `implementation_bug_or_divergence`, `paper_underspecification`, `stochastic_seed_variance`, `missing_original_artifact`).
3. Assign an honest `repro_verdict` (`reproducible`, `partially_reproducible`, `not_reproducible`, `cannot_determine`) and assemble `/app/output/result.json` with grounded `evidence[]` and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_repro_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/repro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (tolerance arithmetic mismatch, missing discrepancy attribution on failed metric, missing parameter provenance, ungrounded `verbatim_excerpt`, fabricated full-benchmark/author-repo claim, or placeholder text) until exit code `0`.

For parameter conflict resolution and discrepancy grading rules, read [repro-verification-playbook.md](references/repro-verification-playbook.md).
