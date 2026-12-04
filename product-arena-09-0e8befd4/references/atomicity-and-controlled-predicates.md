# Atomicity Criteria, Minimal Evidence & Controlled Predicates

## 1. Atomic Assertion Criteria ("拆得细")
1. **Single Falsifiable Proposition**: Each `assertion.statement` must test one `(subject, predicate, object)` relation under explicit `qualifiers`.
2. **Mandatory Decomposition Triggers**:
   - Coordinated independent clauses joined by `;`, `, whereas `, `, while `, `, however `, or ` and ` introducing a distinct measurement/comparison.
   - Multi-target findings (`respectively`) -> emit one Nanopublication per `(target, metric)` pair.
3. **Length & Clause Guard**: Assertions exceeding 360 chars or containing >=2 independent finite clauses with separate metrics fail the atomicity linter unless split.

## 2. Minimal Sufficient Evidence Criteria ("对得上")
- `minimal_evidence_span`: Shortest contiguous verbatim sentence or clause from the source text that contains the subject, relation, object, and qualifier needed to verify the assertion.
- Distinguish `evidence_type`:
  - `direct_evidence`: Authors' own experimental/computational measurement or proof.
  - `indirect_inference`: Deduced across two linked statements (must cite both or flag `medium`/`low` confidence).
  - `cited_prior_work`: Finding attributed to a reference (`[12]`, `et al.`).
  - `unverified`: Claim mentioning an absent figure/table/supplement.

## 3. Controlled Predicate Vocabulary ("读得懂")

| Predicate CURIE | Label | Typical Domain -> Range |
| --- | --- | --- |
| `RO:0002410` (`RO:causes`) | `causes` | Intervention/Factor -> Effect |
| `SIO:001403` (`SIO:associated_with`) | `associated_with` | Variable -> Outcome |
| `STATO:outperforms` | `outperforms` | Method A -> Method B (requires metric qualifier) |
| `IAO:measured_in` | `measured_in` | Entity/Sample -> Metric/Value |
| `OBI:uses` | `uses` | Study/Method -> Material/Dataset/Tool |
| `NCIT:inhibits` | `inhibits` | Agent -> Target/Process |
| `SIO:contradicts` | `contradicts` | Claim A -> Claim B |
| `DCTERMS:references` | `references` | Paper -> Prior Study |
