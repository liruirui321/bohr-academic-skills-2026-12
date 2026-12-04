---
name: citation-reference-manager
version: 2.0.0
description: >-
  Source-bound Citation & Reference Management skill (product-arena-03-429cc14d,
  Writing 04). Parses BibTeX/RIS/EndNote(.enw,.xml)/CSL-JSON libraries and manuscripts,
  audits malformed DOIs/years/pages/authors, performs explainable deduplication with
  anti-false-merge guards, cross-reconciles orphan/uncited keys and renumbers 1..N
  sequentially, auto-formats GB/T 7714-2015 / APA 7th / IEEE / BibTeX, and delivers
  /app/output/result.json honoring live output_contract fields.
---

# Citation & Reference Manager (`product-arena-03-429cc14d`, V2)
# 参考文献与引用管理：挂得对 · 编得顺 · 收得净 · 对得上

Follow this **4-step protocol** for citation auditing, deduplication, renumbering, format conversion, and claim-reference verification. Scripts auto-discover `/input`, `/app/input`, `./input`, or `.` and default outputs to `/app/output` (or `./output` locally). Never fabricate missing DOIs, metadata, or live online API checks.

---

## Step 1 — Parse Multi-Format Libraries & Cross-Reconcile Citations (解析去重与交叉核对)

Run the fast (`< 1s`) deterministic parser & reconciler:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/manage_citations.py \
  --style gbt7714_2015_numeric \
  --out /app/work/citation_audit.json
```
*(In a local non-`/app` workspace, use relative paths `skills/weekly-skill/scripts/...` and `--out work/citation_audit.json`. Set `--style` to `gbt7714_2015_numeric`, `apa_7th_author_year`, `ieee_numeric`, or `bibtex` per `task.md`.)*

`manage_citations.py` parses `.bib`, `.ris`, EndNote `.enw`/`.xml`, CSL-JSON, and `case.json` inline references, then reports:
1. **`library_summary`**: `raw_entry_count - merged_duplicate_count == canonical_entry_count`, plus `cited_count`, `uncited_count`, and `dangling_citation_count`.
2. **`deduplication_log[]`**: tiered merges (`exact_doi`, `exact_arxiv_or_pmid`, `normalized_title_and_first_author`, `preprint_to_published_upgrade`). **Never false-merge** distinct papers by the same author when DOIs differ or titles/years diverge.
3. **`anomalies[]`**: malformed DOIs, invalid years/pages (`start > end`), missing required metadata, and **orphan/dangling in-text citation keys** (`dangling_keys[]`).
4. **`formatted_bibliography[]`**: pre-formatted entries in target style plus `formatted_variants` (`gbt7714`, `apa7`, `ieee`, `bibtex`).

---

## Step 2 — Reconcile In-Text Placement & Sequential Numbering (挂得对 · 编得顺)

1. **Clause-Level Placement (挂得对)**: attach each citation directly to the specific empirical or methodological clause it supports—never dump citations blindly at paragraph end.
2. **Cross-Format Marker Reconciliation**: `manage_citations.py` reconciles `\cite{...}`, `\citep`/`\citet`, Pandoc `[@key]`, numeric `[1]` / `[1-3]`, and `(Author, Year)` markers against all parsed `.bib`, `.ris`, `.enw`, EndNote `.xml`, and CSL-JSON records.
3. **Bidirectional 1..N Sync (编得顺)**: inspect `numbering_sync_map[]` and `updated_manuscript_text`. In numeric styles (`gbt7714`, `ieee`), citations must be numbered **`1..N` contiguously in first-appearance order** across body, captions, and appendices, synchronized 1-to-1 with `formatted_bibliography[]`.
4. **Target Format Rules (制式规范)**:
   - **GB/T 7714-2015**: `[1] 作者. 题名[J/C/M/D/R/EB/OL]. 刊名, 年, 卷(期): 页码. DOI.`
   - **APA 7th**: `Author, A. (Year). Title. Journal, Volume(Issue), Pages. https://doi.org/...`
   - **IEEE**: `[1] A. Author, "Title," Journal, vol. V, no. N, pp. P, Year. doi: ...`
   - **BibTeX**: clean `@article{key, ...}` preserving `doi`, `volume`, `number`, `pages`.

---

## Step 3 — Audit Claim-to-Source Consistency & Emit `/app/output/result.json` (对得上)

1. For each cited claim (`claim_citation_links[]`), assign `support_status` (`supported`, `weak_or_partial`, `mismatch`, `missing_fulltext`, `fabricated_or_unverified`) grounded strictly in supplied local fulltexts/abstracts.
2. Record orphan/dangling keys, malformed metadata, uncited library entries, and offline verification limits in `anomalies_and_fabricated_checks[]` and `uncertainties[]`. **Never claim live Crossref/PubMed/CNKI lookup succeeded when offline.**
3. Emit `/app/output/result.json` (plus `/app/output/formatted_bibliography.txt` and `/app/output/clean_refs.bib`):
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/manage_citations.py \
     --style gbt7714_2015_numeric \
     --out /app/work/citation_audit.json \
     --emit-result \
     --out-dir /app/output
   ```
   Then refine `updated_manuscript_text`, `claim_citation_links[]`, and `uncertainties[]` in `/app/output/result.json` while keeping exact `case_id` and **all fields from live `case.json["output_contract"]`**.

---

## Step 4 — Verify Deliverables Without Deadlocks (复核交付)

Run the zero-deadlock validator:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --audit-json /app/work/citation_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

- **Exit `1` (blocking)**: missing/invalid `result.json`, wrong `case_id`, empty deliverable, missing required `output_contract` file, or placeholder stubs (`TODO`/`TBD`/`FIXME`/`lorem ipsum`). Fix immediately.
- **Exit `0` with `warnings[]`**: inspect any arithmetic conservation, numbering order, false-online-claim, or excerpt-grounding warning and polish if within budget.

---

## Reference Map & Edge-Case Rules

| Edge Case (边界情形) | V2 Handling Rule (处理规则) |
| --- | --- |
| Same first author, different papers | Block merge whenever DOIs conflict or titles/years diverge |
| Preprint + published version | Merge into published venue, record `preprint_to_published_upgrade` + alias |
| Orphan/dangling `\cite{missing}` | Flag in `dangling_keys[]` + `uncertainties[]`; never fabricate entry |
| Malformed DOI or reversed pages (`120-90`) | Flag in `anomalies[]` (`malformed_doi` / `malformed_pages`) for human review |
| Uncited library entry (`uncited_count > 0`) | Keep in `formatted_bibliography` marked `cited: false` and list in `numbering_sync_map` |
| Bilingual CN/EN duplicate titles | Merge only when DOI or first-author + year + concept match; record `bilingual_title_translation_pair` |

- [references/citation-playbook.md](references/citation-playbook.md): deduplication tiers & GB/T 7714 / APA 7th / IEEE rules.
- [references/format-rules.json](references/format-rules.json): machine-readable type codes and status enums.
- [references/output-schema.json](references/output-schema.json): full `result.json` schema.
- **Flexible workspace discovery**: scripts automatically check `--input-dir`, `--case-json` parent, `/input`, `/app/input`, `./input`, and `./materials` without scanning unrelated directories, and default outputs to `/app/output` (or `./output` locally).
- **Dynamic `output_contract` compliance**: `--emit-result` preserves exact `case_id` and populates all live `case.json["output_contract"]` keys (`deliverable`, `preserved_facts`, `evidence_map`, `change_log`, or custom paths).
- **Local sandbox shorthand**: when running in a local workspace with `skills/weekly-skill/`, use `skills/weekly-skill/scripts/...` and `work/` / `output/`.
