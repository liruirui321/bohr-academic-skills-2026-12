# Paper Logic & Argumentation Review Playbook (`challenge-16d4414d`, v2.0.0)

## 1. Five Logic & Argumentation Dimensions
1. `claim_extraction`: Extract core claims and explicit scope qualifiers (`only in vitro`, `within 24h`, `among adults`) across Abstract, Intro, Results, Discussion.
2. `evidence_support`: Verify whether cited data or experiments match the claim's strength (`conclusion exceeds data` / `citation mismatch`). Mark unavailable external citations as `pending_review` (`待复核`).
3. `inference_chain`: Audit premise-to-conclusion steps for logical leaps, unstated assumptions, alternative explanations, and **correlation-to-causation conflation**.
4. `section_coherence`: Cross-check using `unfulfilled_promises_candidates` and `cross_section_numeric_and_polarity_diffs`:
   - Intro promised questions/hypotheses (`H1/H2`, `longitudinal`, `subgroup`, `ablation`, `follow-up`) -> Methods/Results delivery;
   - Methods operational definitions & sample sizes (`N`/`n`) -> Results reported metrics;
   - Table/Figure values, `%`, `p`-values & direction -> Results/Discussion narrative;
   - Abstract takeaways -> Discussion limitations.
5. `severity_and_revision`: Justify severity via impact on main conclusion, correctability, and reproducibility; write concrete sentence-level revisions.

---

## 2. Expanded Attribution & Control Hygiene (Preventing False Positives)
Before flagging a contradiction or logical flaw, inspect `expanded_attribution_control_guards` and classify the target sentence:
- `author_claim`: Direct assertion by the manuscript authors about their question, method, or finding.
- `attributed_viewpoint`: Cited prior work (`"Smith (2020) argued..."`, `"et al."`, `"[12] reported..."`, `"前人研究认为..."`) -> **NOT** an author self-contradiction if it differs from the authors' own thesis.
- `hypothetical_or_control`:
  - Experimental negative/sham/placebo/vehicle controls (`"In the saline vehicle control..."`, `"对照组中..."`) -> **NOT** a contradiction!
  - Counterfactual hypotheticals (`"Assuming linear decay..."`, `"If exposure were doubled..."`, `"假定..."`) -> **NOT** an author factual claim!
  - Explicit Limitations / Future Work (`"A limitation of this study..."`, `"Future studies should..."`, `"本研究局限性在于..."`) -> **NOT** an internal contradiction with main results unless misrepresented in Abstract!
- `cross_section_comparison`: Explicit pairing of two author claims/results across sections (e.g., Abstract vs Results).

---

## 3. Mandatory 6-Facet + 5-Dimension Coverage
`result.facet_coverage` must cover:
- **6 General Facets**: `factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`
- **5 Logic Dimensions**: `claim_extraction`, `evidence_support`, `inference_chain`, `section_coherence`, `severity_and_revision`

---

## 4. Actionable Sentence-Level Revision Standard
Reject vague advice like `"建议补充论证"` or `"建议加强逻辑"`. Every non-passed finding recommendation MUST specify:
1. Target locator (exact file, section, paragraph, sentence, or table);
2. Concrete edit (e.g., downgrade `"proves X causes Y"` -> `"suggests X is associated with Y"` OR add specific missing subgroup/control/reference).
