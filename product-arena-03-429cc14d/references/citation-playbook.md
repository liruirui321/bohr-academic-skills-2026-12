# Citation & Reference Management Playbook (`product-arena-03-429cc14d`)

## 1. Four Core Objectives (挂得对 · 编得顺 · 收得净 · 对得上)

1. **挂得对 (Claim-Level Anchor Precision)**
   - Bind citations directly to the specific empirical, methodological, or definitional clause requiring evidence—never dump all references at the end of a paragraph or only on a figure caption.
   - Handle multi-citation (`[1, 3-5]`, `\cite{a,b}`) and multi-sentence shared claims explicitly, noting which sentence carries which reference.

2. **编得顺 (Sequential Renumbering & Cross-Reference Sync)**
   - After insertions, deletions, or section reordering, renumber references **1..N contiguously by order of first appearance** across body text, figure/table captions, and appendices.
   - Keep in-text citation markers, numbered bibliography list, and `numbering_sync_map` 100% synchronized. Never leave dangling citations (in text but absent from bibliography) or silent gaps (e.g., `[1], [3]` skipping `[2]`).

3. **收得净 (Explainable Deduplication Without False Merges)**
   - Merge duplicates across database exports (BibTeX, RIS, CNKI, EndNote), preprint vs published versions (e.g., arXiv -> journal/conference, preserving published venue while recording preprint `arXiv` ID), and bilingual title pairs when explicitly matched.
   - **Anti-false-merge rule**: Never merge two records solely because they share the same first author or similar venue! If DOIs conflict (`doi_a != doi_b`) or normalized titles/years diverge beyond threshold, keep them separate and log an ambiguity warning if needed.
   - Conservation equation: `raw_entry_count - merged_duplicate_count == canonical_entry_count`.

4. **对得上 (Authenticity, Metadata Integrity & Entailment)**
   - Verify every reference against supplied local libraries/fulltexts (`case.json`, `.bib`, `.ris`, supplied PDFs/abstracts).
   - Detect and flag: (a) malformed or conflicting DOIs/years/venues, (b) entries cited in text that do not exist in any supplied library (`dangling_citation`), (c) claims whose cited paper contradicts or does not support the sentence (`mismatch`), (d) missing fulltext (`missing_fulltext`), and (e) never claim live online Crossref/CNKI/PubMed lookup succeeded when operating offline.

## 2. Target Format Rules
- **GB/T 7714—2015 (Sequential Numeric)**: `[N] 作者. 题名[文献类型标识]. 刊名/出版地, 年, 卷(期): 页码. DOI.` Use `[J]` for journal articles, `[C]` for conference proceedings, `[M]` for monographs/books, `[D]` for theses, `[EB/OL]` for online/preprints.
- **APA 7th (Author-Year)**: `Author, A. A. (Year). Title. Journal, Volume(Issue), Pages. https://doi.org/...`
- **IEEE Numeric**: `[N] A. Author, "Title," Abbrev. Journal, vol. V, no. I, pp. P, Year, doi: ...`
