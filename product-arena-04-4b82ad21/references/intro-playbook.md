# Introduction & Related Work Writing Playbook (`product-arena-04-4b82ad21`)

## 1. CARS / Swales 3-Move Structural Discipline

1. **Move 1 — Establishing Territory (`research_background`)**
   - Open directly with the domain bottleneck, physical/algorithmic constraint, and why existing capability hits a ceiling now.
   - **Ban filler openers**: Never start with *"近年来受到广泛关注"*, *"随着……的快速发展"*, *"In recent years, X has attracted widespread attention"*, or *"With the rapid development of..."*.
2. **Move 2 — Establishing a Niche / Gap (`research_gaps[]`)**
   - Derive every gap explicitly from cited papers' shared limitations, uncovered regimes, or conflicting results (`basis_type` + `supporting_ref_ids[]` bounded verbatim to `/input` sources).
   - If a gap rests on an author hypothesis rather than a cited paper's stated limitation, set `basis_type: "author_judgment"` and log it in `uncertainties[]`.
3. **Move 3 — Occupying the Niche / Contributions (`contributions[]`)**
   - Bind every contribution 1-to-1 to a real `method_or_result_anchor` (`Section 3.2`, `Table 2`, `Fig. 4`) verified in `/input`.
   - **Ban unsupported novelty superlatives** (*"first ever"*, *"unprecedented"*, *"首次提出"*, *"前所未有"*) unless explicitly verified across `/input`.

## 2. Thematic Multi-Axis Related Work (`related_work_groups[]`)

- Group cited literature by **methodological or application axis** (`problem_setting`, `method_route`, `dataset_or_domain`, `evaluation_metric`, `limitation`).
- Synthesize comparative tradeoffs within each axis—**never** output sequential *"Author A did X. Author B did Y."* or chronological *"In 2019... In 2020..."* laundry lists.
- Populate `"not_reported_in_source"` for missing matrix cells; never invent metadata or citations.
- If the supplied literature library is empty or unreadable, report `status: "partial"` or `"cannot_determine"` and record exact gaps in `uncertainties[]`.
