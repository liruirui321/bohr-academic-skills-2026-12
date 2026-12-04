---
name: multi-document-comparative-synthesizer
version: 1.0.0
description: >-
  Evidence-grounded multi-document scientific comparison and synthesis skill
  (challenge-95061011). Reads /input/comparison-workorder.json and all corpus
  documents, builds a unified common-field comparison matrix with exact
  (source_document_id, paragraph_id) provenance, enforces a 6-axis comparability
  gate (task, metric, units, material, pollutant, budget) before any
  quantitative synthesis, retains all noncomparable/unreported conditions, and
  blocks illegal pooling of unlike datasets or dyes.
---

# Multi-Document Scientific Comparison & Synthesis (`challenge-95061011`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/comparison-workorder.json`, `/input/task.md`, and all supplied corpus documents). Work under `/app/work`, deliver `/app/output/result.json` (and any contract tables), and never summarize only a single paper or pool noncomparable datasets, dyes, metrics, or units.

---

## Step 1 — Index Workorder & Every Corpus Document by `(source_document_id, paragraph_id)`

Run the zero-dependency corpus indexer first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_corpus_workorder.py \
  --input-dir /input \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md
```
Confirm from `/app/work/corpus_index.json`:
- `case_id`, `output_contract`, target common fields from `comparison-workorder.json` and `task.md`.
- Complete inventory of ALL supplied corpus documents (`source_document_id` + ordered `paragraph_id` entries).
- Any duplicate/multi-version documents, irrelevant documents, or unreadable/OCR-pending files.

---

## Step 2 — Build Common-Field Comparison Matrix with Exact Cell Provenance

For **every** relevant corpus document (a single-paper summary NEVER satisfies multi-document comparison):
- Map each document onto the same unified common-field schema (`object`, `data_source`, `method`, `experimental_conditions`, `metric`, `units`, `main_conclusion`, `limitations`, plus all workorder-requested fields).
- Every populated cell MUST record:
  - `value`
  - `unit` (or `"unit_not_reported"` for numeric values without units)
  - `metric` (when applicable)
  - `source_document_id` (exact match to the document it came from—never mix papers!)
  - `paragraph_id` (exact `paragraph_id` from `corpus_index.json`)
  - `verbatim_excerpt` (copied strictly from that paragraph)
- If a document does not report a field, explicitly record `"value": "not_reported"`, `"cell_status": "not_reported"`—**never infer or copy missing values from another paper**.

---

## Step 3 — Run the 6-Dimension Comparability Gate BEFORE Any Quantitative Synthesis

Before computing any cross-paper average, range, ranking, or pooled synthesis, evaluate comparability across ALL 6 mandatory dimensions:
1. `task`
2. `metric`
3. `units`
4. `material`
5. `pollutant` (or target analyte / dataset / dye)
6. `budget` (time, dose, compute, token, or reaction budget)

Classify each pair/group honestly (`comparable` | `partially_comparable` | `noncomparable` | `unreported`).
- **DO NOT pool unlike datasets, unlike dyes, unlike pollutants, or mismatched units/metrics.**
- Perform quantitative synthesis **only inside verified `comparable_subsets`** where all 6 axes align; otherwise state `"quantitative_synthesis_allowed": false` and keep comparisons strictly qualitative/stratified.

---

## Step 4 — Retain Noncomparable/Unreported Conditions & Explain Conflicts

- Populate `noncomparable_conditions` and `unreported_conditions` with every excluded or missing condition—never silently drop them.
- In `conflict_attributions`, classify multi-paper agreement (`consistent` | `partially_consistent` | `contradictory` | `inconclusive`) and trace divergences to specific differences in sample, dataset, material, pollutant/dye, experimental condition, budget, or evaluation metric, citing `(source_document_id, paragraph_id)` for each side.

---

## Step 5 — Deliver `/app/output/result.json` & Pass 12-Point Anti-Pooling Validation

Write `/app/output/result.json` (and optional `comparison_matrix.md` / `comparison_matrix.csv` if required by `output_contract`), then run:
```bash
python3 -B /skills/weekly-skill/scripts/validate_comparison_output.py \
  --case-json /input/case.json \
  --corpus-index /app/work/corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (single-paper coverage, missing `source_document_id` or `paragraph_id`, cross-paper excerpt swap, missing comparability axis, `ILLEGAL_POOLING` across unlike datasets/dyes/units, dropped noncomparable/unreported conditions, or placeholder text) until exit code `0`.

For detailed comparability rules and conflict-attribution taxonomy, read [comparison-playbook.md](references/comparison-playbook.md).
