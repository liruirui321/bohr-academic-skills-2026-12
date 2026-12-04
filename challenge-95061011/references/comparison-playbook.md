# Multi-Document Scientific Comparison Playbook (`challenge-95061011`)

## 1. Four Core Quality Pillars

1. **Unified Schema (对得齐)**: Every supplied paper maps onto the exact same common-field definitions (`object`, `data_source`, `method`, `conditions`, `metric`, `units`, `main_conclusion`, `limitations`).
2. **Attributed Cells (填得准)**: Every cell records `value`, `unit`, `metric`, `source_document_id`, `paragraph_id`, and `verbatim_excerpt` from the paper it names. Unreported values are recorded as `"not_reported"`.
3. **Comparability-Gated Synthesis & Conflict Attribution (说得清)**: Test all 6 comparability axes (`task`, `metric`, `units`, `material`, `pollutant`, `budget`) BEFORE quantitative pooling. Never pool unlike datasets, dyes, pollutants, or mismatched units. Trace agreement/contradictions to exact sample, method, condition, or metric differences.
4. **Full Auditability (查得回)**: Every cell and conflict claim cites `(source_document_id, paragraph_id)` so any human reviewer can recompute or spot-check directly against the source text.

---

## 2. Six-Dimension Comparability Gate

Before pooling two or more papers into any `comparable_subsets` quantitative synthesis, test:
1. **Task** (e.g., adsorption vs photocatalysis vs classification vs regression)
2. **Metric** (e.g., removal efficiency % vs rate constant k vs F1 vs RMSE)
3. **Units** (e.g., `mg/g` vs `mmol/g`, `min^-1` vs `h^-1`, `%`)
4. **Material** (e.g., catalyst/adsorbent/model family)
5. **Pollutant / Dataset / Dye** (e.g., Rhodamine B vs Methylene Blue vs Cr(VI); Dataset A vs Dataset B)
6. **Budget** (e.g., reaction time, catalyst dose, initial concentration, compute/token budget)

Only papers rated `comparable` across **all 6 axes** may enter a pooled quantitative synthesis; all noncomparable or unreported conditions MUST be preserved in `noncomparable_conditions` and `unreported_conditions`.

---

## 3. 12-Point Deterministic Validation (`validate_comparison_output.py`)

1. Valid UTF-8 `result.json`, exact `case_id`, all `output_contract` files/fields present.
2. Valid `status` enum + non-empty `status_reason`.
3. Multi-document coverage (`>= 2` documents, covering all relevant supplied corpus documents).
4. Every populated cell has valid `source_document_id` and valid `paragraph_id` in `corpus_index.json`.
5. Verbatim excerpt matches the exact cited `source_document_id` (prevents cross-paper swaps).
6. Unreported cells explicitly marked `"not_reported"` and retained in `unreported_conditions`.
7. All 6 comparability dimensions (`task`, `metric`, `units`, `material`, `pollutant`, `budget`) explicitly evaluated.
8. `ILLEGAL_POOLING` gate: blocks quantitative synthesis across documents differing or `noncomparable` on any of the 6 dimensions (including unlike datasets/dyes).
9. Noncomparable conditions explicitly retained in `noncomparable_conditions`.
10. Conflict attributions cite valid `(source_document_id, paragraph_id)` for all involved papers.
11. Numeric cells co-record `unit` and `metric`.
12. Zero placeholder strings (`TODO`, `TBD`, `placeholder`, `lorem ipsum`).
