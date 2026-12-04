# Paper Logic & Argumentation Review Playbook (`challenge-16d4414d`)

## 1. Five Logic & Argumentation Dimensions
1. `claim_extraction`: Extract core claims and explicit scope qualifiers (`only in vitro`, `within 24h`, `among adults`) across Abstract, Intro, Results, Discussion.
2. `evidence_support`: Verify whether cited data or experiments match the claim's strength (`conclusion exceeds data` / `citation mismatch`).
3. `inference_chain`: Audit premise-to-conclusion steps for logical leaps, unstated assumptions, alternative explanations, and **correlation-to-causation conflation**.
4. `section_coherence`: Cross-check:
   - Intro promised questions/hypotheses -> Results delivery;
   - Methods operational definitions -> Results reported metrics;
   - Table/Figure values & direction -> Text narrative;
   - Abstract takeaways -> Discussion limitations.
5. `severity_and_revision`: Justify severity via impact on main conclusion, correctability, and reproducibility; write concrete sentence-level revisions.

---

## 2. Attribution Hygiene (Preventing False Positives)
Before flagging a contradiction or logical flaw, classify the target sentence:
- `author_claim`: Direct assertion by the manuscript authors about their question, method, or finding.
- `attributed_viewpoint`: Cited prior work (`"Smith et al. proposed..."`, `"前人研究认为..."`) -> **NOT** an author self-contradiction if it differs from the authors' own thesis!
- `hypothetical_or_control`: Explicit negative/sham control or counterfactual condition (`"In the vehicle control..."`, `"Assuming linear decay..."`, `"对照组中..."`) -> **NOT** a contradiction!
- `cross_section_comparison`: Explicit pairing of two author claims/results across sections (e.g., Abstract vs Results).

---

## 3. Mandatory 6-Facet + 5-Dimension Coverage
`result.facet_coverage` must cover:
- **6 General Facets**: `factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`
- **5 Logic Dimensions**: `claim_extraction`, `evidence_support`, `inference_chain`, `section_coherence`, `severity_and_revision`

---

## 4. Actionable Sentence-Level Revision Standard
Reject vague advice like `"建议补充论证"` or `"建议加强逻辑"`. Every non-passed finding recommendation MUST specify:
1. Target locator (which sentence/section/table);
2. Concrete edit (e.g., downgrade `"proves X causes Y"` -> `"suggests X is associated with Y"` OR add specific missing analysis/control/reference).
