---
name: nanopublication-assertion-extractor
version: 1.0.0
description: >-
  Atomic Nanopublication decomposition, minimal-evidence binding, and
  provenance-chain export skill (product-arena-09-0e8befd4, Reading 14).
  Splits compound scientific paragraphs into falsifiable single-claim assertions
  with qualifiers, controlled predicates, verbatim minimal evidence spans,
  full pubinfo metadata, atomicity/quality linting, and JSON-LD/TriG export.
---

# Scientific Nanopublication Builder & Linter (Reading 14)

Follow this 5-step protocol for every case (`/input/case.json`, `task.md`, and supplied source documents). Work under `/app/work`, deliver final outputs under `/app/output` (including `result.json` with `case_id` and all `output_contract` fields, plus machine-readable `nanopubs.jsonld`), and never stuff whole paragraphs into one assertion.

---

## Step 1 — Inspect Source Metadata, Paragraphs & Boundaries

Run the zero-dependency source inspector first:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_nanopub_source.py \
  --input-dir /input \
  --out /app/work/source_index.json \
  --md-out /app/work/source_index.md
```
Confirm from `/app/work/source_index.json`:
- `case_id`, `output_contract`, and specific assertion/export targets in `task.md`.
- Publication metadata (`doi`, `title`, `authors`, `year`, `version`, `source_hash`) and `has_pdf_pages`.
- Sentence-split index (`sentences[]`) with exact `source_id`, `section`, `paragraph_id`, `page` (when `has_pdf_pages: true`), and any unreadable/scanned/missing-figure flags.

---

## Step 2 — Decompose Compound Claims into Atomic Assertions

Follow [atomicity-and-controlled-predicates.md](references/atomicity-and-controlled-predicates.md):
1. **One falsifiable claim per Nanopublication**: Split multi-clause sentences (`and`, `;`, `whereas`, `while`, `however`, `respectively`) into separate atomic assertions instead of packing compound results into a single record.
2. **Preserve qualifiers**: Keep experimental conditions, thresholds, populations, and negative/null results inside `assertion.qualifiers` so conditional findings are not overgeneralized.
3. **Controlled predicates**: Map each assertion's predicate to the controlled vocabulary (`RO:causes`, `SIO:associated_with`, `STATO:outperforms`, `IAO:measured_in`, `OBI:uses`, `NCIT:inhibits`, `SIO:contradicts`, `DCTERMS:references`).

---

## Step 3 — Bind Minimal Sufficient Evidence & Full Pubinfo

For each Nanopublication unit (`head`, `assertion`, `provenance`, `pubinfo`):
- **`provenance`**: Select the **minimal sufficient verbatim span** (`minimal_evidence_span`) from `source_index.json` that directly supports the assertion; classify `evidence_type` (`direct_evidence` | `indirect_inference` | `cited_prior_work` | `unverified`), `confidence`, and `confidence_rationale`.
- **`pubinfo`**: Populate `doi`, `title`, `authors`, `year`, `version`, `source_hash` from actual input metadata (mark `"unreported"` if absent; never fabricate DOI/year).

---

## Step 4 — Build, Lint, Deduplicate & Export Machine-Readable Nanopubs

```bash
python3 -B /skills/weekly-skill/scripts/build_and_lint_nanopub.py \
  --case-json /input/case.json \
  --source-json /app/work/source_index.json \
  --draft /app/work/nanopub_draft.json \
  --out-dir /app/output
```
Verify `/app/output/result.json` and `/app/output/nanopubs.jsonld` include:
- `result.nanopublications[]` (each with `head`, `assertion`, `provenance`, `pubinfo`).
- `result.quality_audit` (`flagged_compound_splits`, `deduplicated_pairs`, `contradictions`, `missing_provenance_flags`).
- `evidence[]`, honest `status` (`"success"` | `"partial"` | `"unreadable"` | `"cannot_determine"` | `"failed"`), `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 12-Point Deterministic Validation

```bash
python3 -B /skills/weekly-skill/scripts/validate_nanopub_output.py \
  --case-json /input/case.json \
  --source-json /app/work/source_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (compound/overbroad assertions failing atomicity lint, missing head/assertion/provenance/pubinfo fields, invalid predicate, ungrounded `minimal_evidence_span`, fabricated `page` on non-PDF input, or placeholders) until exit code `0`.
