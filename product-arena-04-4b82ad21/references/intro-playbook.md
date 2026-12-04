# Introduction & Related Work Writing Playbook (`product-arena-04-4b82ad21`)

## 1. Four Core Objectives (立得住 · 分得清 · 说得实 · 对得上)

1. **立得住 (Grounded Research Background — Zero Empty Clichés)**
   - Open directly with the domain bottleneck, physical/algorithmic constraint, and why existing capability hits a ceiling now.
   - **Ban filler openers**: Never start with *"近年来受到广泛关注"*, *"随着……的快速发展"*, *"In recent years, X has attracted widespread attention"*, or *"With the rapid development of..."*.

2. **分得清 (Thematic Grouping & Cross-Work Comparison)**
   - Group cited literature by **problem setting**, **methodological route**, **data/evaluation protocol**, or **compute/assumption tradeoff** (`related_work_groups[]`).
   - Compare works within each group on accuracy, assumptions, and failure boundaries—**never** output a chronological *"Smith (2020) did A. Lee (2021) did B. Wang (2022) did C."* list.
   - Paraphrase prior claims faithfully within each paper's actual experimental conditions.

3. **说得实 (Evidence-Backed Gap Derivation)**
   - Derive every `research_gaps[]` item explicitly from cited papers' shared limitations, uncovered regimes, or conflicting results (`basis_type` + `supporting_ref_ids[]`).
   - If a gap rests on an author hypothesis rather than a cited paper's stated limitation, set `basis_type: "author_judgment"` and note it in `uncertainties[]`.

4. **对得上 (1-to-1 Contribution Alignment & Citation Integrity)**
   - Bind every `contributions[]` entry to a real `method_or_result_anchor` (e.g., `Section 3.2`, `Table 2 (+3.4 F1)`, `Fig. 4`) verified in the supplied manuscript/experiment files. Never overclaim beyond measured metrics or tested domains.
   - Ensure every cited key exists in the supplied local bibliography (`unverified_or_hallucinated_refs` must be empty, or flagged if unresolved in input drafts).
   - If the supplied literature library is empty or fulltext is missing, report `status: "partial"` or `"cannot_determine"` rather than inventing citations from memory.
