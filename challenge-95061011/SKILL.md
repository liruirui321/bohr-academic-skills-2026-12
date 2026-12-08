---
name: multi-document-comparative-synthesizer
version: 2.1.0
description: >-
  Evidence-grounded multi-document scientific comparison and synthesis skill
  (challenge-95061011). Auto-discovers input directories, indexes workorders and
  corpus documents with exact (source_document_id, paragraph_id, page, locator)
  provenance, enforces strict comparability guards (task, metric, units, material,
  pollutant, budget, dataset, assay) before pooling, classifies synthesis relations,
  isolates contradictions/minority findings, and emits symmetric result.json.
---

# Multi-Document Scientific Comparison & Synthesis (`challenge-95061011`)

Auto-discovers inputs across `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only implicit directories. Work under `/app/work`, deliver symmetric `/app/output/result.json` (plus any explicitly contract-required files; zero unrequested sidecars), and never summarize only a single paper or pool noncomparable datasets, dyes, assays, metrics, or units.

---

## Step 1 — Index Corpus & Extract Canonical Comparison Matrix

```bash
python3 -B /skills/weekly-skill/scripts/inspect_corpus_workorder.py \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md
```

Verify in `/app/work/corpus_index.json`:
- **Readability Audit**: Record each file's `read_status` (`ok`, `needs_ocr`, `empty`, `unreadable`, `encrypted`); never invent text for unreadable or scanned PDFs.
- **Canonical Matrix & Cell Provenance**: Extract `method`, `dataset_or_population`, `sample_size`, `primary_metric`, `key_finding`, `assumptions_or_limitations`, plus the 6 comparability axes (`task`, `metric`, `units`, `material`, `pollutant`, `budget`). Every populated cell locks `value`, `unit` (or `unit_not_reported`), `source_document_id`, `paragraph_id`, `page`, `locator`, and `verbatim_excerpt` from that exact document.
- **Unreported Fields**: Record `"value": "not_reported_in_doc"`, `"cell_status": "not_reported"`, and track them in `unreported_conditions`—never copy or infer across papers.

---

## Step 2 — Enforce Strict Comparability Gate & Classify Synthesis Relations

Before any quantitative synthesis:
1. Evaluate all document pairs across `task`, `metric`, `units`, `material`, `pollutant`, and `budget`, plus `dataset_or_population` and `assay` boundaries.
2. Pool numeric values **only** inside verified `comparable_subsets` where all comparability dimensions align (`ILLEGAL_POOLING` blocks mixing unlike datasets, dyes, assays, metrics, or units).
3. Classify pairwise relations explicitly in `synthesis_relations`:
   - `corroborated_agreement`: comparable studies agreeing in direction and compatible magnitude.
   - `complementary_scope`: studies covering distinct tasks, materials, datasets/dyes, or metrics without conflict.
   - `version_time_evolution`: revisions, preprints, or longitudinal updates (`v1` -> `v2` or earlier -> later year) of the same system.
   - `direct_contradiction`: opposing claim directions or incompatible quantitative outcomes on overlapping scope; cite `(source_document_id, paragraph_id, verbatim_excerpt)` for both sides and isolate boundary conditions in `conflict_attributions`.
4. Preserve every conflicting or minority study in `minority_findings_preserved` and retain all excluded regimes in `noncomparable_conditions`.

---

## Step 3 — Build `/app/output/result.json` & Pass Deterministic Validation

```bash
python3 -B /skills/weekly-skill/scripts/synthesize_comparison.py \
  --corpus-index /app/work/corpus_index.json \
  --out-dir /app/output

python3 -B /skills/weekly-skill/scripts/validate_comparison_output.py \
  --corpus-index /app/work/corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

Emit `status="success", uncertainties=[]` on clean solvable multi-document comparisons (even when documents disagree or span noncomparable scopes); reserve `status="partial"` or `"cannot_determine"` for scanned/OCR-pending PDFs, corrupt inputs, or `< 2` readable documents. Keep `result.json` top-level keys 100% symmetric (never copy `output_contract` path specs as keys) and resolve errors until exit code `0`.

---

## Failure & Edge-Case Handling

- **Single-paper or omitted corpus docs**: Reject; cover all supplied docs or log unreadable ones in `excluded_or_unreadable_documents`.
- **Cross-paper attribution swap**: Verify every `verbatim_excerpt` and locator belongs to its cited `(source_document_id, paragraph_id)`.
- **Illegal pooling**: Never pool differing datasets, dyes, assays, metrics, units, or budgets; stratify noncomparable studies separately.

For full field definitions and conflict taxonomy, read [comparison-playbook.md](references/comparison-playbook.md).
