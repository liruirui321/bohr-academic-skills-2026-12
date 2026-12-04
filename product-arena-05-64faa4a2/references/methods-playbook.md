# Methods & Experiments Writing Playbook (`product-arena-05-64faa4a2`)

## 1. Core Principles (写得全 · 写得准 · 做得着 · 说得住)

1. **写得全 (Completeness across 6 pillars)**
   - **Method Steps**: Turn scattered lab/code notes into an ordered sequence. Each step specifies `inputs`, `operation`, `outputs`, and `stop_or_decision_condition`. Never collapse multi-stage pipelines (e.g., preprocessing → training → calibration → evaluation) into one vague sentence.
   - **Experimental Setup**: Separate **Training**, **Validation**, and **Test** procedures explicitly. Record hardware (GPU/CPU count, memory), software versions (Python, PyTorch/TensorFlow, CUDA), random seeds, and repeat counts (`n_runs`).
   - **Parameters & Provenance**: Build a parameter table (`name`, `value`, `unit`, `target_component`, `source_file`, `locator`, `verification_status`) and keep every number in prose strictly identical to the table.
   - **Datasets & Splits**: Specify dataset name, exact version/snapshot date, sample counts, preprocessing/filtering rules, split ratios, randomization/stratification strategy, and subset roles.
   - **Baselines & Controls**: Specify each baseline's name, implementation/version, whether compute/hyperparameter-tuning budget matches the proposed method (`equal_budget_status`), evaluation metrics, and statistical significance tests.
   - **Reproducibility & Limitations**: Provide an executable reproduction checklist (repo/commit, env file, CLI command, data access) and tie limitations to **concrete failure regimes** (e.g., domain shift, class imbalance <1%, sequence length >4096) rather than generic boilerplate ("future work will improve performance").

2. **写得准 (Zero-Fabrication & Conflict Detection)**
   - Never smooth over missing parameters by inventing typical defaults (e.g., do NOT write `AdamW (lr=1e-4, batch_size=32)` unless `lr=1e-4` and `batch_size=32` actually appear in `case.json`, configs, code, or logs).
   - When config, code, log, and existing draft disagree (e.g., `config.yaml` has `epochs: 50` while `draft.md` says `100 epochs` or `train.log` ran `30`), mark `verification_status: "conflict_detected"`, log both sources in `conflicts_and_gaps[]`, and add an entry to `author_confirmation_items[]`.

3. **做得着 (Actionable Reproducibility)**
   - Always check whether the materials specify: (a) software/package versions, (b) hardware/device, (c) random seeds, (d) repeat runs, (e) exact preprocessing/split criteria, (f) CLI entrypoint or protocol steps. Any missing item becomes an explicit `gap_category` entry rather than silent omission.

4. **说得住 (Honest Gaps & Concrete Limitations)**
   - Every gap or unverified claim must be flagged in `author_confirmation_items[]` and `uncertainties[]` with a specific `manual_review_target`.
   - Status mapping:
     - `"success"`: All 6 elements populated from verified sources, zero unresolved value conflicts, zero critical missing reproducibility fields.
     - `"partial"`: Draft and structured extraction delivered, but one or more source conflicts, missing parameters, or missing reproducibility fields require author confirmation.
     - `"cannot_determine"`: Input materials lack core method/experiment facts needed to draft without guessing.
     - `"failed"`: Input unreadable or corrupted.
