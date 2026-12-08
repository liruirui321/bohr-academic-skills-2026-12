# Literature & Bibliographic Data Cleaning Playbook (`challenge-f4bca185`)

## 1. Rule Priority Order

1. **Row Identity & Raw Value Lock (`R001`)**: Preserve `source_row_id`, `source_doc`, `raw_value`, `raw_unit`, and raw bibliographic fields verbatim.
2. **Multi-Format Ingestion & Text Repair (`R030–R032`)**: Parse `.bib`, `.ris`, `.csv`, `.tsv`, `.json`, `.jsonl`. Strip UTF-8 BOM, repair reversible mojibake (`R030`), unescape HTML entities & LaTeX diacritics (`R031`), and normalize whitespace/punctuation (`R032`). Log unrecoverable `\ufffd` or corrupt files in `uncertainties[]`.
3. **Bibliographic Canonicalization (`R040–R044`)**:
   - DOI (`R040`): strip URL/prefix noise -> lowercase `10.xxxx/...` (invalid DOIs stay `null`, never fabricated).
   - PMID (`R041`): digits-only string (invalid PMIDs stay `null`).
   - arXiv ID (`R042`): canonical ID without URL/prefix (version recorded separately).
   - Authors (`R043`): normalize to `"Last, First"` list.
   - Journal & Year (`R044`): parse integer year `[1400, 2100]`; invalid years stay `null` and enter `pending_review[]`.
4. **Measurement Alignment, Missingness & Unit Conversion (`R002–R019`)**: Map aliases, keep missing tokens strictly `null`, convert known units with formulas, and quarantine unknown units.
5. **Context-Safe Deduplication & Field Completeness Merge (`R020`, `R050–R051`)**:
   - Bibliographic dedup: exact (`exact_doi`, `exact_pmid`, `exact_arxiv`, `exact_bib`) then normalized (`normalized_title + first_author + year`), merging missing fields into the survivor rather than losing metadata, while refusing to merge records with conflicting non-empty DOIs/PMIDs.
   - Measurement dedup (`R020`): merge only when `(source_doc, entity, metric, condition_signature, normalized_value, raw_value)` match identically.
   - Scientific conflict (`R021`): preserve conflicting values and flag `scientific_conflict`.
6. **Reconciliation & Status**: Guarantee `raw_records - exact_duplicates_removed - normalized_duplicates_removed == unique_records`. Keep `status="success"` on solvable messy bibliographies; reserve `"partial"` for unresolved unknown units, scientific conflicts, corrupt/unreadable files, or unrecoverable field errors.
