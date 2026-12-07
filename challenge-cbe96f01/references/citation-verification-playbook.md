# Citation & Fact Verification Playbook (`challenge-cbe96f01`)

## 1. Atomic Claim Decomposition & 4-State Support Matrix
Break compound or multi-citation sentences (`"X reduces Y by 20% in patients [1,2]"`) into atomic `(claim, cited_ref)` pairs before judging support:
1. **`full_support`**: Provided source matches claim entity, scope, numeric/unit values, statistical direction, and attribution.
2. **`partial_support`**: Source supports part of the claim, or the manuscript inflates scope (`in vitro` / murine / subgroup -> human clinical / overall), drops boundary conditions, or relies on secondary citation laundering (`"as cited in [1]"`).
3. **`unsupported`**: Source reports the opposite direction (`direction_flip`), incompatible metric/unit/`p`-value (`numeric_mismatch`), wrong author/year (`citation_misattribution`), unrelated topic, or is marked `RETRACTED` / `Withdrawn`.
4. **`unable_to_determine`**: External paper full text is absent from `/input/` -> MUST be marked `verification_status: "pending_review"` (`待复核`), NEVER guessed.

---

## 2. Parity & Source Reliability Checks
- **Numeric / Unit / Statistical-Direction Parity**: Compare magnitudes, percentages, `p`-values, `N`/`n`, units (`mg/kg` vs `ug/kg`), and effect polarity (`increase`/`significant` vs `decrease`/`null`/`non-significant`) between claim and cited source, and across Abstract / Methods / Results / Tables.
- **Scope Inflation**: Flag transitions from cell culture, animal models (`mouse`, `murine`, `rat`), pilot studies, or subgroup/correlation results to broad human clinical or causal claims.
- **Citation Misattribution & Reference Integrity**: Flag orphan `[N]` citations missing from Bibliography, uncited references, and `(Author, Year)` mismatches against the bibliography.
- **Retraction, Erratum & Preprint Tiering**: Flag `RETRACTED` / `Withdrawn` / `Erratum` / `Corrigendum` signals without disclosure, and preprints (`bioRxiv`, `medRxiv`, `arXiv`, `SSRN`) presented as settled peer-reviewed consensus.
- **Secondary Citation Laundering**: Flag indirect citations (`"cited in"`, `"reviewed in"`, `"quoted by"`, `"apud"`, `"转引自"`) that attribute primary empirical claims to a secondary source without consulting the primary paper.

---

## 3. Mandatory 6-Facet Coverage & Category/Severity Calibration
Cover `factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, and `academic_norms`:
- `factual_error` (`critical`/`major`/`minor`): verified contradiction in numbers, direction, attribution, or retraction notice.
- `insufficient_evidence` (`critical` only if core thesis unsupported; else `major`/`minor`/`info`): missing citation, unprovided source (`pending_review`), scope inflation, or secondary laundering.
- `compliance_issue` (`critical`/`major`/`minor`): missing/contradictory Ethics/IRB, COI, Data/Code Availability, or duplicate submission.
- `advisory` (`minor`/`info`, NEVER `critical`): non-defective clarity/completeness improvement.

---

## 4. Honest Status & Reproducible Locators
- Set `status.code = "success"` when all materials in `/input/` are readable and all cited claims are verifiable offline (even if defects are found). Use `"partial"` only when input extraction is incomplete (e.g., scanned PDFs) or cited sources are `unable_to_determine`.
- Every finding MUST provide `file`, `section`, `page` (`1`-indexed int for PDF, else `null`), `paragraph`, canonical `locator_string` (`paper.pdf#P4:Sec:Results:paragraph3`), and exact verbatim `source_quote` present in `source_index.json`.
