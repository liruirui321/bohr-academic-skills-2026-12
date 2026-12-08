---
name: citation-fact-verifier
version: 1.1.0
description: >-
  Source-bound citation verification, atomic claim decomposition, and scientific
  fact/norm audit skill (challenge-cbe96f01). Decomposes sentences into atomic
  claims, checks quote/paraphrase/numeric/unit/statistical-direction parity,
  catches scope inflation, misattribution, retracted/preprint misuse, and
  secondary citation laundering, and marks unprovided sources pending_review.
---

# Citation & Fact Verification Protocol (`challenge-cbe96f01`)

Follow this 4-step source-bound workflow on `/input/case.json`, `/input/task.md`, and local materials (`.pdf`, `.docx`, `.txt`, `.md`, `.bib`, `.ris`, `.tex`, `.json`, `.jsonl`, `.csv`, `.tsv`). Never fabricate citations, external full texts, or unverified quotes.

## Step 1 — Deterministic Extraction & Atomic Claim Decomposition

Run the pre-flight inspector to emit `/app/work/inspection.json` and `/app/work/source_index.json`:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_citation_case.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json
```
Review `inspection.json` before making judgments:
- Confirm `case_id`, `output_contract`, and `files[].extraction_status`: if any PDF has `scanned_pages` or unreadable/empty text, log exact pages in `uncertainties` and `unchecked_items`—never guess unreadable text.
- Inspect `atomic_claims`, `citation_claim_alignments`, `cross_section_numeric_conflicts`, `source_reliability_cues`, and `norms_audit`:
  - **Atomic decomposition**: split multi-citation (`[1,2]`, `[1–3]`) and multi-clause sentences into single claim-to-reference pairs.
  - **Numeric/unit/direction parity**: catch flipped signs (`+4.2%` vs `-4.2%`), statistical metric swaps (`SD` vs `SEM`), wrong `%`/`p`-values/`N`/dose values/units (`mg/kg` vs `ug/kg`), and Abstract-vs-Methods-vs-Table contradictions.
  - **Quote-drift, scope & attribution**: catch altered negations (`negation_flip`), dropped qualifying conditions (`"only at pH < 5"`), causal/population/`in vitro`-to-human extrapolation, `(Author, Year)`/`[N]` misattribution, `RETRACTED`/`Erratum`/preprint-as-settled misuse, and secondary citation laundering (`as cited in`, `reviewed in`).

## Step 2 — Six-Facet Coverage & Four-State Citation Verdict

Inspect `/app/work/source_index.json` (and raw files) across **all 6 facets** plus task `review_facets`:
1. **`citation_support`**: assign `citation_support_verdict` per atomic claim:
   - `full_support`: source matches claim scope, qualifying conditions, numeric/sign/metric values, direction, and attribution.
   - `partial_support`: source supports part of claim, or claim drops boundary conditions, inflates scope/causality, cites undisclosed erratum, or launders secondary review.
   - `unsupported`: source contradicts claim (flipped direction/negation/sign/metric/unit/value) or cites retracted/misattributed/orphan work.
   - `unable_to_determine`: full text of cited external work is absent from `/input/` -> MUST set `verification_status: "pending_review"` and never guess support.
2. **`factual_verification`**: source reliability tier (peer-reviewed vs preprint vs secondary vs retracted/erratum) and cross-section numeric consistency.
3. **`method_design`**: verify cited protocols, organisms/cohorts, baselines, and controls match actual usage.
4. **`statistical_reporting`**: verify reported `p`-values, CIs, sample sizes, and significance phrasing against tables/captions/sources.
5. **`argument_chain`**: detect causal leaps, circular citations, subgroup-to-overall generalizations, and missing controls.
6. **`academic_norms`**: verify authorship/attribution, Ethics/IRB, COI, Data/Code availability, and Funding statements.

## Step 3 — Grounded Reporting, Severity & Honest Status

Every item in `result.findings` MUST satisfy:
- **Exact Locator**: `location` has `file`, `section`, `page` (integer for PDFs, else `null`), `paragraph`, and canonical `locator_string` (`file#P3:Sec:Results:paragraph2`).
- **Verbatim Quote**: `source_quote` MUST be an exact substring from `/app/work/source_index.json`.
- **Category & Severity**: separate `factual_error`, `insufficient_evidence`, `compliance_issue`, `advisory`, `passed`; `advisory` != `critical`; justify `severity_rationale` and give actionable `recommendation`.
- **Honest `status.code`**: use `"success"` when local materials are readable and cited claims are resolvable from `/input/` (even with defects); use `"partial"` only for incomplete extraction or `unable_to_determine` sources.

Write `/app/output/result.json` (`case_id`, `result`, `evidence`, `status`, `uncertainties`, `changes`, `output_contract`); `summary.overall_assessment` MUST strictly mirror only findings enumerated in `findings[]`—never claim unenumerated defects.

## Step 4 — Deterministic Grounding & Contract Audit

Run the auditor until exit code `0`:
```bash
python3 -B /skills/weekly-skill/scripts/audit_citation_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Fix any flagged failure before completion. See [citation-verification-playbook.md](references/citation-verification-playbook.md), [output-schema.json](references/output-schema.json), and [config-schema.json](references/config-schema.json).
