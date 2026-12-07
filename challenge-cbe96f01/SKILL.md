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

Follow this 4-step source-bound workflow on `/input/case.json`, `/input/task.md`, and local materials (`.pdf`, `.docx`, `.txt`, `.md`, `.bib`, `.ris`, `.tex`, `.json`, `.jsonl`, `.csv`, `.tsv`). Never fabricate missing citations, external full texts, or unverified quotes.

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
  - **Numeric/unit/direction parity**: catch flipped signs/effects (increase vs decrease, null vs significant), wrong `%`/`p`-values/`N`/units, and Abstract-vs-Methods-vs-Table contradictions.
  - **Scope & attribution checks**: catch `in vitro`/animal/subgroup-to-human/overall scope inflation, `(Author, Year)` or `[N]` misattribution, `RETRACTED`/`Withdrawn`/`Erratum`/preprint-as-settled misuse, and secondary citation laundering (`as cited in`, `reviewed in`).

## Step 2 — Six-Facet Coverage & Four-State Citation Verdict

Inspect `/app/work/source_index.json` (and raw files) across **all 6 facets** plus task `review_facets`:
1. **`citation_support`**: assign `citation_support_verdict` per atomic claim:
   - `full_support`: source matches claim scope, numeric/unit values, statistical direction, and attribution.
   - `partial_support`: source supports part of claim, or claim over-generalizes/inflates scope or drops conditions.
   - `unsupported`: source contradicts claim (flipped direction/metric/entity) or cites retracted/misattributed work.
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
- **Category & Severity**: separate `factual_error`, `insufficient_evidence`, `compliance_issue`, `advisory`, `passed`; `advisory` cannot be `critical`; justify severity in `severity_rationale`; supply specific actionable `recommendation`.
- **Honest `status.code`**: use `"success"` when all local materials are readable and all cited claims are resolvable from `/input/` (even when defects are found); use `"partial"` only when extraction is incomplete or external sources are `unable_to_determine`.

Write `/app/output/result.json` with `case_id`, `result`, `evidence`, `status`, `uncertainties`, `changes`, and all `output_contract` fields.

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
