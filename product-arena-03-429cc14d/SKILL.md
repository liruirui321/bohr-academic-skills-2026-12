---
name: citation-reference-manager
version: 1.1.0
description: >-
  Source-bound Citation & Reference Management skill (product-arena-03-429cc14d,
  Writing 04). Parses BibTeX (nested braces/@string/@comment), RIS, CSL-JSON, EndNote,
  and plain reference lists; reconciles in-text markers (\cite, [@key], [1-3],
  Author-Year); deduplicates with field-completeness merge and anti-false-merge guards;
  formats GB/T 7714-2015, APA 7th, IEEE, Vancouver, and BibTeX; and audits
  claim-level support without fabricating metadata or online lookups.
---

# Citation & Reference Manager (`product-arena-03-429cc14d`)

Follow this 5-step protocol for `/input/case.json`, `/input/task.md`, manuscripts, bibliography files, and local abstracts/fulltexts. Work under `/app/work`, write final deliverables to `/app/output` (`result.json` with exact `case_id` and all `output_contract` fields—zero unrequested sidecars), and never fabricate DOIs, metadata, or live Crossref/CNKI lookups.

---

## Step 1 — Parse Multi-Format Libraries & Audit Metadata

Run the zero-dependency citation manager:
```bash
python3 -B /skills/weekly-skill/scripts/manage_citations.py \
  --input-dir /input \
  --style gbt7714_2015_numeric \
  --out /app/work/citation_audit.json
```
Set `--style` per `task.md`/`case.json` (`gbt7714_2015_numeric`, `apa_7th_author_year`, `ieee_numeric`, `vancouver_numeric`, or `bibtex`). Inspect `library_summary`, `anomalies[]` (`missing_metadata`, `malformed_doi`, `malformed_year`, `malformed_pages`, `missing_doi`, `dangling_citation`), `orphan_citations[]`, and `uncited_entries[]`.

---

## Step 2 — Explainable Deduplication & Anti-False-Merge Audit (收得净)

Review `deduplication_log[]` and `canonical_entries[]`:
1. Merge duplicates only via explicit tiers in [format-rules.json](references/format-rules.json) (`exact_doi`, `exact_arxiv_or_pmid`, `normalized_title_and_first_author`, `preprint_to_published_upgrade`, `bilingual_title_translation_pair`).
2. Complete missing fields across matched duplicates (upgrading preprint venue to published venue) without fabricating any field.
3. **Never false-merge** distinct papers by the same author when DOIs conflict or titles/years diverge; preserve `raw_entry_count - merged_duplicate_count == canonical_entry_count`.

---

## Step 3 — Claim-Level Anchoring & Bidirectional Sync (挂得对 · 编得顺)

1. Attach each citation to the specific empirical/methodological clause it supports—never dump citations blindly at paragraph end.
2. Reconcile `\cite{a,b}`, `[@key]`, `[1-3]`, and `(Author, Year)` markers across body, captions, and appendices against `numbering_sync_map[]` and `formatted_bibliography[]`.
3. In numeric styles, keep `updated_manuscript_text` numbered **`1..N` contiguously in first-appearance order**, preserving DOIs, volume/issue/pages, and GB/T 7714 type codes (`[J]`/`[C]`/`[M]`/`[D]`/`[EB/OL]`).

---

## Step 4 — Grounded Claim Verification & `/app/output/result.json` (对得上)

1. Assign `support_status` (`supported`, `weak_or_partial`, `mismatch`, `missing_fulltext`, `fabricated_or_unverified`) for `claim_citation_links[]` strictly from supplied local sources.
2. Set `status="success"` when citations reconcile cleanly without orphan/corrupt entries; set `"partial"` only on genuine unresolvable `orphan_citations`, corrupt metadata, missing critical fields/DOIs, or unsupported claims.
3. Write `/app/output/result.json` honoring [output-schema.json](references/output-schema.json) and all live `output_contract` fields, with verbatim `evidence[]` and honest `uncertainties[]`.

---

## Step 5 — Non-Deadlocking Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/citation_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any fatal `exit 1` schema/contract/`case_id`/placeholder/fabrication error; review advisory `warnings[]` (`exit 0`). For formatting templates and edge cases, read [citation-playbook.md](references/citation-playbook.md).
