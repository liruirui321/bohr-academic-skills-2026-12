# Relation Vocabulary, Entity Alignment & Provenance Rules

## 1. Controlled Relation Types & Directionality

| `relation_type` | Direction (`source_node -> target_node`) | Evidence Standard |
| --- | --- | --- |
| `USES` | Study/Method/Task -> Material/Method/Dataset | Explicit operational use by authors (not mere background mention) |
| `APPLIES_TO` | Method/Material -> Task/Sample | Explicit application target |
| `MEASURED_BY` | Material/Method/Sample -> Metric | Quantitative or qualitative evaluation binding |
| `COMPARES_WITH` | Method/Material A -> Method/Material B | Direct controlled comparison in same study |
| `OUTPERFORMS` | Method/Material A -> Method/Material B | Requires explicit metric + condition + comparison baseline |
| `SUPPORTS` | Claim/Finding A -> Claim/Hypothesis B | Direct empirical or statistical support |
| `CONTRADICTS` | Claim/Finding A -> Claim/Finding B | Explicit conflict intra-paper or cross-paper (must keep conditions separate) |
| `PART_OF` | Component/Substep -> System/Workflow | Structural composition |
| `CAUSES_OR_ASSOCIATED_WITH` | Factor -> Outcome | Distinguish causal vs correlational in `conditions` |
| `REPORTED_IN` | Claim/Metric -> Study/Condition | Anchors numerical finding to its study condition |

Every edge MUST tag `assertion_origin`:
- `author_direct`: Direct experimental, analytical, or reported result by the paper's own authors.
- `cited_review`: Statement attributed to prior literature ("Previous studies [12] showed...").
- `speculative`: Hypothesis, future outlook, or hedged inference ("may", "might", "could suggest").

---

## 2. Cross-Paper Alignment vs. Non-Merge Rules

1. **Allowed Concept Merges (`merge_decisions[]`)**:
   - Exact abbreviation definitions (`Full Term (ABBR)` -> `Full Term`), case/hyphenation variants, or verified synonyms referring to the **same abstract method, metric, or chemical/biological concept**.
   - Must log `merged_node_id`, `variants[]`, `source_ids[]`, `merge_basis`, and verbatim provenance from each paper.
2. **Forbidden Merges (`non_merge_conflicts[]`)**:
   - **Physical samples / cohorts / specimens**: Even if both papers study "graphene" or "patient cohort", Paper 1's sample and Paper 2's sample remain separate `paper_scoped_instance` nodes (`Sample` / `Dataset` / `Condition`).
   - **Model instances / hyperparameters / experimental conditions**: Never merge numerical metrics, temperatures, dosages, or sample sizes across studies into one conclusion.
   - **Homonyms / acronym collisions**: Same abbreviation standing for different expansions across papers must remain separate nodes and be logged in `non_merge_conflicts[]`.
   - **Same-paper multi-format files**: `secondary-material.json` and `secondary-publisher.xml` belonging to the same paper share one `source_id` and NEVER count as cross-paper alignment.

---

## 3. Provenance & Pagination Rules

- When `has_pdf_pages` is `false` (JATS XML, JSON paragraph arrays, Markdown), use `paragraph_id` (e.g. `sec2-p3` or publisher JATS ID) and `section`. Set `page: null` (or omit `page`). **Never invent a synthetic `page: 1` and call it an original PDF page.**
- When `has_pdf_pages` is `true` (actual PDF input), record 1-indexed integer `page` together with `block_id`/`paragraph_id`.
- Every `verbatim_excerpt` must appear verbatim (whitespace-normalized) in the indexed text of that `source_id`.
- Root `doi`, `title`, and `authors` in `case.json` or `primary-material.json` belong strictly to Paper 1 unless `corpus-manifest.json` explicitly specifies another paper's fields.
