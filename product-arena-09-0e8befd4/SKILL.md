---
name: nanopublication-extractor
version: 2.0.0
description: >-
  Atomic Nanopublication decomposition, semantic SPO extraction, controlled ontology predicate
  binding, provenance anchoring, and JSON-LD packaging skill (product-arena-09-0e8befd4,
  Reading 14, V2). Auto-discovers /input or workspace inputs, tolerates missing case.json,
  splits compound clauses into atomic assertions, validates Nanopub JSON-LD non-blockingly,
  and honors live output_contract fields in /app/output/result.json.
---

# 文献原子化知识抽取 | Nanopublication Extractor (`product-arena-09-0e8befd4` V2)

Follow this **4-step deterministic pipeline** to transform scientific papers into atomic, provenance-bound Nanopublications (`head`, `assertion`, `provenance`, `pubinfo`) plus valid JSON-LD at **`/app/output/result.json`** and **`/app/output/nanopubs.jsonld`**, dynamically honoring all live `output_contract` fields and `case_id`.

> **Core Integrity Rules / 核心规则 (原子化 · 受控词表 · 最小证据 · 诚实回溯)**:
> 1. **一图一事 (Strict Atomicity)**: Every Nanopublication encodes **one atomic scientific claim** (`assertion.statement` ≤ 360 chars). Never cram `; whereas ...` or multi-clause comparisons into one assertion.
> 2. **受控谓词 (Controlled Ontology Predicates)**: Use only approved CURIEs: `RO:causes`, `RO:0002410`, `SIO:associated_with`, `SIO:001403`, `STATO:outperforms`, `IAO:measured_in`, `OBI:uses`, `NCIT:inhibits`, `SIO:contradicts`, `DCTERMS:references`.
> 3. **语义主宾 (Semantic SPO, Not Blind Slices)**: Extract meaningful `subject` and `object` entities/claims around the core relation verb—never emit arbitrary word-count slices.
> 4. **最小证据与边界 (Minimal Span & Honest PDF Status)**: Bind every assertion to a verbatim `minimal_evidence_span` + `paragraph_id` (+ `page` only for PDFs). Encrypted or scanned pages MUST trigger `unreadable`/`partial` status—never fabricate text or page numbers.

---

## Step 1 — Auto-Discover Sources & Split Atomic Candidates (~1s)

Run the V2 source indexer & atomic statement splitter (auto-discovers `/input`, `/app/input`, `./input`; tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_nanopub_source.py \
  --out /app/work/source_index.json \
  --md-out /app/work/source_index.md
```
Inspect `/app/work/source_index.json`:
- `case_id` and live `output_contract` fields/files;
- `sources[].metadata`: title, authors, year, DOI, SHA-256 hash, `has_pdf_pages`, `encrypted`, `needs_ocr_pages`;
- `sources[].atomic_candidates[]`: pre-split atomic clause candidates with `suggested_predicate` and exact paragraph/sentence/page locators.

---

## Step 2 — Build & Refine Nanopublications + JSON-LD (<1s)

Run the V2 Nanopublication builder & JSON-LD exporter (uses verb-pivot SPO extraction and honors `output_contract`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_and_lint_nanopub.py \
  --source-json /app/work/source_index.json \
  --out-dir /app/output
```
For high-precision cases, optionally write `/app/work/draft_nanopubs.json` with domain-refined `subject`/`object`/`qualifiers` (`polarity`, `evidence_type`, `confidence_rationale`) and re-run with `--draft /app/work/draft_nanopubs.json`.

Verify key quality points in `/app/output/result.json`:
- Every compound clause (`;`, `whereas`, `while`) is split into separate `NP-xxx` records.
- `evidence_type` accurately distinguishes `direct_evidence`, `cited_prior_work`, `indirect_inference`, and `unverified` (figure-only without numeric data).
- `pubinfo` carries `title`, `authors`, `year`, `doi`, `version`, `source_hash` (with `"unreported"` where absent in source metadata).

---

## Step 3 — Validate Nanopub Structure & JSON-LD Non-Blockingly (<1s)

Run the V2 controlled-predicate & JSON-LD validator:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_nanopub_output.py \
  --source-json /app/work/source_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Inspect `lint_summary` and `warnings[]`—if any compound leak or invalid CURIE appears, fix in **at most one quick polish pass** and re-run `build_and_lint_nanopub.py`.
- **Exit 1 (`critical_errors` non-empty)**: Only occurs for missing/invalid `result.json`, empty deliverable, `case_id` mismatch (when present), missing `output_contract` field/file, or unreplaced placeholder (`TODO`/`TBD`). Resolve and re-run once.

---

## Step 4 — Terminate Cleanly & Report Grounded Summary

Confirm `/app/output/result.json` and `/app/output/nanopubs.jsonld` exist, honor every key in `output_contract`, and contain zero placeholders. Return a concise final summary citing extracted count, `status`, `lint_summary`, and any `uncertainties`.

---

## Controlled Predicate & Status Reference

| Controlled CURIE | Relation Meaning | Typical Evidence Trigger |
| --- | --- | --- |
| `STATO:outperforms` | Superior benchmark/metric performance | "outperformed", "exceeded", "higher than" |
| `NCIT:inhibits` | Suppression or reduction of target activity | "inhibited", "suppressed", "reduced" |
| `RO:causes` | Direct mechanistic/experimental causation | "caused", "induced", "led to" |
| `OBI:uses` | Method, catalyst, or assay utilization | "using", "utilized", "employed" |
| `IAO:measured_in` | Quantitative measurement with value/unit | Numerical metric + unit (`%`, `°C`, `MPa`) |
| `SIO:contradicts` | Conflicting finding across claims/studies | "contradicted", "inconsistent with" |
| `SIO:associated_with` | Correlational or general association | Default non-causal relational claim |

## Four-Part Nanopublication Structure & Dynamic Contract / 四段式结构与契约映射

| Nanopub Section | Required Fields | Integrity Rule |
| --- | --- | --- |
| `head` | `np_id`, `uri`, `version`, `schema_version` | Unique `NP-xxx` ID and content-hash URN |
| `assertion` | `statement`, `subject`, `predicate{curie,label}`, `object`, `qualifiers`, `polarity` | One atomic claim (≤360 chars), controlled CURIE |
| `provenance` | `evidence_type`, `minimal_evidence_span`, `source_id`, `paragraph_id`, `page`, `confidence` | Exact text span; `page=null` for non-PDF inputs |
| `pubinfo` | `title`, `authors`, `year`, `doi`, `version`, `source_hash` | Use `"unreported"` if metadata lacks DOI/year |

- **Dynamic `output_contract`**: Always write `/app/output/result.json` + `/app/output/nanopubs.jsonld`, preserving `case_id` and mirroring every top-level field or file path requested by `case.json["output_contract"]`.
- **PDF & OCR Boundary**: Never invent `page` numbers on `.md`/`.txt`/`.xml`/`.json` sources; flag encrypted PDFs as `unreadable` and scanned pages as `partial` in `uncertainties[]`.
- Schemas & rules: [references/atomicity-and-controlled-predicates.md](references/atomicity-and-controlled-predicates.md) and [references/nanopub-schema.json](references/nanopub-schema.json).
- Status guide: `success` (clean readable extraction), `partial` (OCR-needed pages or partial gaps), `unreadable` (encrypted or empty text layer), `cannot_determine` / `failed` (corrupted inputs).
