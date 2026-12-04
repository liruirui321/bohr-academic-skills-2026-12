---
name: citation-reference-manager
version: 1.0.0
description: >-
  Source-bound Citation & Reference Management skill (product-arena-03-429cc14d,
  Writing 04). Parses BibTeX/RIS/JSON libraries and manuscripts, performs explainable
  deduplication with anti-false-merge guards, renumbers citations 1..N sequentially in
  first-appearance order with bidirectional body-bibliography sync, converts formats
  (GB/T 7714-2015, APA 7th, IEEE), audits claim-level support against local sources,
  and flags dangling, mismatched, or fabricated entries without fabricating metadata.
---

# Citation & Reference Manager (`product-arena-03-429cc14d`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, manuscripts, `.bib`/`.ris`/JSON bibliographies, and supplied source abstracts/fulltexts). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate missing DOIs, metadata, or live Crossref/CNKI lookups.

---

## Step 1 — Inventory Manuscript & Reference Libraries

Run the zero-dependency citation manager first:
```bash
python3 -B /skills/weekly-skill/scripts/manage_citations.py \
  --input-dir /input \
  --style gbt7714_2015_numeric \
  --out /app/work/citation_audit.json
```
Confirm from `/app/work/citation_audit.json`:
- `case_id`, target citation standard from `task.md`/`case.json` (`gbt7714_2015_numeric`, `apa_7th_author_year`, `ieee_numeric`, or `bibtex`).
- `library_summary` (`raw_entry_count`, `merged_duplicate_count`, `canonical_entry_count`, `cited_count`, `uncited_count`, `dangling_citation_count`).
- Any `anomalies[]` (missing metadata, dangling keys).

---

## Step 2 — Explainable Deduplication & Anti-False-Merge Audit (收得净)

Review `deduplication_log[]` and raw records:
1. Merge duplicates only via explicit tiers in [format-rules.json](references/format-rules.json) (`exact_doi`, `exact_arxiv_or_pmid`, `normalized_title_and_first_author`, `preprint_to_published_upgrade`, `bilingual_title_translation_pair`).
2. **Never false-merge** distinct papers by the same author when DOIs differ or titles/years diverge.
3. Preserve conservation: `raw_entry_count - merged_duplicate_count == canonical_entry_count`, with explicit `merge_reason` and `merged_from_ids`.

---

## Step 3 — Claim-Level Placement & Bidirectional Numbering Sync (挂得对 · 编得顺)

1. Attach each citation directly to the specific empirical/methodological clause needing support—not dumped at paragraph end.
2. When numeric style applies, renumber citations **1..N contiguously in order of first appearance** across body, captions, and appendices (`numbering_sync_map[]`), keeping `updated_manuscript_text` and `formatted_bibliography[]` 100% synchronized.
3. Verify every formatted entry preserves key identifiers (DOI, volume/issue/pages, GB/T 7714 type codes `[J]`/`[C]`/`[M]`/`[D]`/`[EB/OL]`).

---

## Step 4 — Verify Claim-to-Reference Consistency & Assemble `/app/output/result.json` (对得上)

1. For each checked claim (`claim_citation_links[]`), assign `support_status` (`supported`, `weak_or_partial`, `mismatch`, `missing_fulltext`, `fabricated_or_unverified`) grounded in supplied local fulltexts/abstracts.
2. Flag metadata conflicts, dangling citations, and unverified entries in `anomalies_and_fabricated_checks[]` and `uncertainties[]`. **Never claim online API verification succeeded when offline.**
3. Write `/app/output/result.json` (plus any editable manuscript/bibliography files required by `output_contract`) with `case_id`, `result`, `evidence[]` (verbatim excerpts), `status`, `status_reason`, and `uncertainties[]`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/citation_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (arithmetic mismatch, missing merge reason, non-sequential `[1..N]` numbering, dangling in-text citation, fabricated online claim, ungrounded `verbatim_excerpt`, or placeholder text) until exit code `0`.

For formatting templates and deduplication edge cases, read [citation-playbook.md](references/citation-playbook.md).
