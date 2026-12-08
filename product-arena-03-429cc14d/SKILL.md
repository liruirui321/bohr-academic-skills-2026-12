---
name: citation-reference-manager
version: 1.1.0
description: >-
  Source-bound Citation & Reference Management skill (product-arena-03-429cc14d,
  Writing 04). Auto-discovers BibTeX/RIS/CSL-JSON/plain libraries and manuscripts,
  performs explainable deduplication with anti-false-merge guards, renumbers citations
  1..N in first-appearance order with bidirectional body-bibliography sync, formats
  GB/T 7714-2015 / APA 7th / IEEE / Vancouver / BibTeX cleanly, and audits claim
  consistency without fabricating missing metadata or online API lookups.
---

# Citation & Reference Manager (`product-arena-03-429cc14d`)

Follow this 5-step protocol for every case (`case.json`, `task.md`, manuscripts, `.bib`/`.ris`/CSL-JSON/plain bibliographies, and local sources). Scripts auto-discover `/input`, `/app/input`, `./input`, `./materials`, or `.` when `--input-dir` or `--case-json` is omitted, and default outputs to `/app/output` (or `./output` locally). Never fabricate DOIs or live Crossref/CNKI lookups.

---

## Step 1 — Inventory Manuscript & Reference Libraries

Run the zero-dependency citation manager (flags optional via path auto-discovery):
```bash
python3 -B /skills/weekly-skill/scripts/manage_citations.py \
  --style gbt7714_2015_numeric \
  --out /app/work/citation_audit.json
```
Confirm from `citation_audit.json`:
- `case_id`, target citation standard from `task.md`/`case.json` (`gbt7714_2015_numeric`, `apa_7th_author_year`, `ieee_numeric`, `vancouver`, or `bibtex`).
- `library_summary` (`raw_entry_count`, `merged_duplicate_count`, `canonical_entry_count`, `cited_count`, `uncited_count`, `dangling_citation_count`).
- Any `anomalies[]` (`dangling_citation`, `malformed_doi`, `malformed_pages`, `missing_doi`, `missing_metadata`).

---

## Step 2 — Explainable Deduplication & Anti-False-Merge Audit (收得净)

Review `deduplication_log[]` and raw records:
1. Merge duplicates only via explicit tiers in [format-rules.json](references/format-rules.json) (`exact_doi`, `exact_arxiv_or_pmid`, `normalized_title_and_first_author`, `preprint_to_published_upgrade`, `bilingual_title_translation_pair`).
2. **Never false-merge** distinct papers by the same author when DOIs differ or titles/years diverge.
3. Preserve conservation (`raw_entry_count - merged_duplicate_count == canonical_entry_count`), expand `@string` macros, ignore `@comment`/`@preamble`, and preserve `{Cu$_{2}$O}` math subscripts.

---

## Step 3 — Claim-Level Placement & Bidirectional Numbering Sync (挂得对 · 编得顺)

1. Attach each citation directly to the specific empirical/methodological clause needing support—not dumped at paragraph end.
2. Renumber `\cite{...}`, `[@...]`, `(Author, Year)` (including co-author `& Park` disambiguation), and `[1-3]` **1..N contiguously in first-appearance order** (`numbering_sync_map[]`), keeping `updated_manuscript_text` and `formatted_bibliography[]` 100% synced.
3. Verify zero `..` double dots and preserve DOI, volume/issue/pages, and GB/T 7714 type codes (`[J]`/`[C]`/`[M]`/`[D]`/`[EB/OL]`).

---

## Step 4 — Verify Claim Consistency & Emit Contract Deliverables (对得上)

1. Assign `support_status` (`supported`, `weak_or_partial`, `mismatch`, `missing_fulltext`, `fabricated_or_unverified`) grounded in supplied local fulltexts/metadata.
2. Flag metadata conflicts, dangling citations, and unverified entries in `anomalies_and_fabricated_checks[]` and `uncertainties[]`. Emit `result.json` + all contracted editable deliverables (`--emit-result`) with symmetric top-level keys (`status="success", uncertainties=[]` only when clean; `"partial"` only on genuine gaps) and zero unrequested archive/media sidecars.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --audit-json /app/work/citation_audit.json \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (arithmetic mismatch, missing merge reason, non-sequential `[1..N]`, dangling marker, fabricated online claim, ungrounded `verbatim_excerpt`, or placeholder text) until exit code `0`.

For formatting templates and deduplication edge cases, read [citation-playbook.md](references/citation-playbook.md).
