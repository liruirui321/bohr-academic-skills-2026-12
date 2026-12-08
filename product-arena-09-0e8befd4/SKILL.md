---
name: nanopublication-extractor
version: 2.1.0
description: >-
  Atomic Nanopublication decomposition, 4-named-graph JSON-LD/TriG serialization,
  controlled ontology predicate binding, negative-polarity & qualifier preservation,
  and provenance anchoring skill (product-arena-09-0e8befd4, Reading 14).
---

# Nanopublication Extractor (`product-arena-09-0e8befd4`)

Transform scientific papers into atomic, provenance-bound 4-named-graph Nanopublications (`head`, `assertion`, `provenance`, `pubinfo`) at `/app/output/result.json` and `/app/output/nanopubs.jsonld`, honoring `case_id` and all `output_contract` fields without unrequested sidecars.

> **Core Integrity Rules**:
> 1. **Strict Atomicity (一图一事)**: One falsifiable claim per Nanopub (`statement` <= 360 chars). Split `;`, `, whereas`, `, while`, `, but`, and `respectively` multi-target clauses into separate `NP-xxx` items.
> 2. **4-Named-Graph & Controlled Ontology**: Link `np:Nanopublication` via `np:hasAssertion`, `np:hasProvenance`, `np:hasPublicationInfo`; declare `np:`, `prov:`, `pav:`, `dct:`, `xsd:`, `obo:`/`ro:`; use only approved CURIEs (`RO:causes`, `RO:0002410`, `SIO:associated_with`, `SIO:001403`, `STATO:outperforms`, `IAO:measured_in`, `OBI:uses`, `NCIT:inhibits`, `SIO:contradicts`, `DCTERMS:references`).
> 3. **Polarity, Qualifiers & Evidence**: Preserve negative polarity (`does not inhibit` -> `polarity: "negative", negated: true`), experimental conditions (`temperature`, `concentration_or_pressure`), and `prov:wasDerivedFrom` + verbatim `minimal_evidence_span` + `paragraph_id` (`page=null` for non-PDF).
> 4. **Honest Status & Zero Ungrounded URIs**: Solvable clean inputs MUST emit `status: "success"`. Flag encrypted PDFs as `unreadable` and scanned OCR pages as `partial`. Never fabricate `page` numbers or fake URIs like `doi.org/unreported`.

---

## Step 1 — Inspect Sources & Split Atomic Candidates

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_nanopub_source.py \
  --out /app/work/source_index.json --md-out /app/work/source_index.md
```

- Auto-discovers `/input`, `/app/input`, `./input` (tolerates missing `case.json`, UTF-8/latin-1 fallbacks).
- Check `sources[].metadata` (`doi`, `year`, `encrypted`, `needs_ocr_pages`) and `atomic_candidates[]` (`suggested_predicate`, `polarity`, `negation_cue`).

---

## Step 2 — Build 4-Graph Nanopublications & JSON-LD / TriG

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_and_lint_nanopub.py \
  --source-json /app/work/source_index.json --out-dir /app/output --trig-out /app/work/nanopubs.trig
```

- Optionally pass `--draft /app/work/draft_nanopubs.json` with domain-refined `subject`, `object`, `qualifiers`, `polarity`, and `evidence_type` (`direct_evidence` | `cited_prior_work` | `indirect_inference` | `unverified`).
- Cross-assertion polarity conflicts are logged in `quality_audit.contradictions`. Only emit `.trig` in `/app/output/` when requested by `output_contract`.

---

## Step 3 — Validate Non-Blockingly & Verify Contract

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_nanopub_output.py \
  --source-json /app/work/source_index.json --out-dir /app/output \
  --trig /app/work/nanopubs.trig --out /app/work/validation_report.json
```

- **Exit 0 (`valid: true`)**: Zero critical errors. Fix any `warnings[]` (compound leaks, invalid CURIEs, polarity mismatches, ungrounded spans/URIs, invalid TriG/JSON-LD) in at most one polish pass.
- **Exit 1**: Only for missing/invalid `result.json`, empty deliverable on `success`/`partial`, `case_id` mismatch, missing `output_contract` field/file, or placeholders (`TODO`/`TBD`).

## Step 4 — Final Output & Controlled Reference

Confirm `/app/output/result.json` and `/app/output/nanopubs.jsonld` exist with zero placeholders and zero unrequested sidecars.

| Section / CURIE | Required Semantics | Reference |
| --- | --- | --- |
| `head` / `np:Nanopublication` | `np_id`, `uri`, `np:hasAssertion`, `np:hasProvenance`, `np:hasPublicationInfo` | [nanopub-schema.json](references/nanopub-schema.json) |
| `assertion` / `np:Assertion` | Atomic SPO, controlled CURIE, `qualifiers`, `polarity`, `negated` | [atomicity-and-controlled-predicates.md](references/atomicity-and-controlled-predicates.md) |
| `provenance` / `np:Provenance` | `prov:wasDerivedFrom`, `minimal_evidence_span`, `source_id`, `paragraph_id`, `page` | `page=null` for non-PDF |
| `pubinfo` / `np:PublicationInfo` | `dct:title`, `pav:createdBy`, `dct:issued`, `dct:identifier` (only if DOI exists) | `"unreported"` if absent |

**Predicates**: `STATO:outperforms` (superior metric), `NCIT:inhibits` (suppression/reduction), `RO:causes` (causation), `OBI:uses` (method/material use), `IAO:measured_in` (quantitative metric+unit), `SIO:contradicts` (conflict), `SIO:associated_with` (association), `DCTERMS:references` (citation).
**Status**: `success` (clean readable), `partial` (OCR pages), `unreadable` (encrypted/empty text layer), `cannot_determine` / `failed` (corrupted input).
