# Multi-Document Scientific Comparison Playbook (`challenge-95061011`)

## 1. Canonical Matrix Fields & Provenance Rules

Align every readable corpus document across the canonical matrix without cross-document misattribution:
- `method`, `dataset_or_population`, `sample_size`, `primary_metric`, `key_finding`, `assumptions_or_limitations`
- Plus the 6 comparability axes (`task`, `metric`, `units`, `material`, `pollutant`, `budget`) and workorder-requested fields.
- Every populated cell carries `value`, `unit`, `source_document_id`, `paragraph_id`, and `verbatim_excerpt` from that exact document.
- Unreported fields use `"value": "not_reported_in_doc"`, `"cell_status": "not_reported"` and are preserved in `unreported_conditions`.

## 2. Six-Dimension Comparability Gate

Before pooling two or more papers into `comparable_subsets`, test `task`, `metric`, `units`, `material`, `pollutant` (analyte/dataset/dye), and `budget`. Only documents aligned across all 6 axes may be quantitatively pooled; others remain stratified in `noncomparable_conditions`.

## 3. Four-Way Synthesis Relation Taxonomy

Classify cross-document relationships explicitly in `synthesis_relations`:
1. **`corroborated_agreement`**: comparable documents agreeing in claim direction and compatible outcome magnitude.
2. **`complementary_scope`**: documents covering distinct materials, pollutants/datasets, tasks, or metrics without conflict.
3. **`version_time_evolution`**: revisions, preprints, or longitudinal updates (`v1` -> `v2` or earlier -> later year) of the same study/system.
4. **`direct_contradiction`**: opposing claim directions or incompatible quantitative outcomes on overlapping scope; record `(source_document_id, paragraph_id, verbatim_excerpt)` for both sides and preserve minority findings in `minority_findings_preserved` without smoothing them over.

## 4. Clean Status Discipline

- `status="success"`: all corpus documents are readable (`>= 2`) and synthesized honestly (preserving contradictions, noncomparable conditions, and `not_reported_in_doc` cells).
- `status="partial"` / `"cannot_determine"`: reserved for scanned/OCR-pending PDFs, corrupt/empty files, or `< 2` readable documents.
