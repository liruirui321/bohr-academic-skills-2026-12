---
name: multi-document-comparative-synthesizer
version: 2.0.0
description: >-
  Evidence-grounded multi-document scientific comparison and synthesis skill
  (challenge-95061011). Aligns documents across a canonical comparison matrix
  with exact (source_document_id, paragraph_id) provenance, enforces a 6-axis
  comparability gate (task, metric, units, material, pollutant, budget) before
  pooling, classifies synthesis relations (corroborated_agreement,
  complementary_scope, version_time_evolution, direct_contradiction), and
  preserves minority findings and not_reported_in_doc cells without smoothing.
---

# Multi-Document Scientific Comparison & Synthesis (`challenge-95061011`)

Follow this protocol for `/input/case.json`, `/input/comparison-workorder.json`, `/input/task.md`, and all corpus documents. Work under `/app/work`, deliver `/app/output/result.json` (plus any explicitly contract-required files), and never pool noncomparable datasets, dyes, metrics, or units.

## Step 1 — Index Corpus & Extract Canonical Comparison Matrix

```bash
python3 -B /skills/weekly-skill/scripts/inspect_corpus_workorder.py \
  --input-dir /input \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md
```

Verify in `/app/work/corpus_index.json`:
- Every supplied file's `read_status` (`ok`, `needs_ocr`, `empty`, `unreadable`); never invent text for unreadable or scanned PDFs.
- Canonical comparison matrix fields (`method`, `dataset_or_population`, `sample_size`, `primary_metric`, `key_finding`, `assumptions_or_limitations`) plus the 6 comparability axes (`task`, `metric`, `units`, `material`, `pollutant`, `budget`).
- Every populated cell locks `source_document_id`, `paragraph_id`, and `verbatim_excerpt` from that exact document—never swap excerpts across papers.
- Unreported fields use `"value": "not_reported_in_doc"`, `"cell_status": "not_reported"`, and are tracked in `unreported_conditions`.

## Step 2 — Enforce 6-Axis Comparability Gate & Classify Synthesis Relations

Before any quantitative synthesis:
1. Evaluate all document pairs across `task`, `metric`, `units`, `material`, `pollutant`, and `budget`.
2. Pool numeric results **only** inside verified `comparable_subsets` where all 6 axes align (`ILLEGAL_POOLING` blocks mixing unlike dyes, datasets, or units).
3. Classify pairwise relations explicitly in `synthesis_relations`:
   - `corroborated_agreement`: comparable studies agreeing in direction and compatible outcome magnitude.
   - `complementary_scope`: studies covering distinct tasks, materials, pollutants/datasets, or metrics without conflict.
   - `version_time_evolution`: revisions, preprints, or longitudinal updates (`v1` -> `v2` or earlier -> later year) of the same system.
   - `direct_contradiction`: opposing claim directions or incompatible quantitative outcomes on overlapping scope; cite `(source_document_id, paragraph_id, verbatim_excerpt)` for each side.
4. Preserve every conflicting or minority study in `minority_findings_preserved` rather than smoothing over disagreements, and retain all excluded regimes in `noncomparable_conditions`.

## Step 3 — Build `/app/output/result.json` & Pass Deterministic Validation

```bash
python3 -B /skills/weekly-skill/scripts/synthesize_comparison.py \
  --corpus-index /app/work/corpus_index.json \
  --case-json /input/case.json \
  --out-dir /app/output

python3 -B /skills/weekly-skill/scripts/validate_comparison_output.py \
  --case-json /input/case.json \
  --corpus-index /app/work/corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

Keep `status="success"` on clean solvable multi-document comparisons (even when documents disagree or span noncomparable scopes); reserve `status="partial"` or `"cannot_determine"` for scanned/OCR-pending PDFs, corrupt inputs, or `< 2` readable documents. Emit zero unrequested sidecars in `/app/output/`. Resolve any validation error until exit code `0`.

## Failure & Edge-Case Handling
- **Single-paper or omitted corpus docs**: Reject; cover all supplied docs or record unreadable/irrelevant ones in `excluded_or_unreadable_documents`.
- **Cross-paper attribution swap**: Verify every `verbatim_excerpt` belongs to its cited `(source_document_id, paragraph_id)`.
- **Illegal pooling**: Never pool differing datasets, dyes, metrics, units, or budgets; stratify noncomparable studies separately.

For full field definitions and conflict taxonomy, read [comparison-playbook.md](references/comparison-playbook.md).
