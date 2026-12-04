# Citation & Fact Verification Playbook (`challenge-cbe96f01`, V2)

## 1. Core Principle: Citation Presence != Claim Support
A manuscript can list a syntactically valid bibliography entry (numbered `[k]`, author-year `(Smith, 2020)`, or `.bib` `@article`) while still committing a citation or factual error:
1. **Over-claim (`partial_support`)**: Cited paper shows in-vitro or correlation results, manuscript claims clinical efficacy or causation.
2. **Misdirection (`unsupported`)**: Cited paper reports the opposite direction, or measures a different metric/species/cutoff.
3. **Unverifiable External Source (`unable_to_determine`)**: External paper text is absent from inputs and offline tools cannot retrieve it -> MUST be labeled `verification_status: "pending_review"` (`待复核`), NEVER guessed.
4. **Full Alignment (`full_support`)**: Provided source excerpt supports the exact claim, magnitude, direction, and scope.

---

## 2. Source Reliability Tiers & Version/Retraction Checks
- **Tier 1 (Peer-reviewed primary / official dataset / guideline)**: Check version, errata, corrigenda.
- **Tier 2 (Preprints: arXiv / bioRxiv / medRxiv / SSRN / Research Square)**: Valid to cite as *unreviewed preprints*, defective if presented as settled peer-reviewed consensus or if superseded.
- **Tier 3 (Secondary review / textbook / news / unverified blog)**: Flag when a quantitative empirical claim relies solely on a secondary citation instead of the primary study.
- **Retraction / Expression of Concern / Withdrawn**: Immediately flag `critical` `factual_error` if a cited work carries a retraction/withdrawal notice without explicit discussion.

---

## 3. Mandatory 6-Facet Coverage Matrix

| Facet Key | Scope | Minimum Check |
| --- | --- | --- |
| `factual_verification` | Dates, entities, source tiers, cross-section numbers (`N`, `%`, units) | Cross-check Abstract vs Methods vs Results vs Tables via `numeric_cross_check_table` |
| `citation_support` | In-text `[k]` and `(Author, Year)` vs Bibliography & `.bib` & local sources | 4-state verdict (`full_support`/`partial_support`/`unsupported`/`unable_to_determine`), orphan & uncited checks |
| `method_design` | Cited protocols, baselines, control specs | Verify cited methods match manuscript's actual usage |
| `statistical_reporting` | Reported p-values, CIs, test stats vs tables/citations | Flag contradictions between text claims and tabulated statistics |
| `argument_chain` | Inference from cited facts/data to conclusion | Spot logical leaps, circular citations, missing caveats |
| `academic_norms` | Authorship, duplicate publication signals, Data/Code, Ethics/IRB, COI | Check presence and internal consistency of norm statements |

---

## 4. Category & Severity Calibration

| Category | Meaning | Allowed Severities |
| --- | --- | --- |
| `factual_error` | Verified contradiction with source text, numbers, bibliography, or retraction notice | `critical`, `major`, `minor` |
| `insufficient_evidence` | Missing citation, unprovided source (`pending_review`), over-claim beyond citation, unstated caveat | `major`, `minor`, `info` (or `critical` only if primary thesis lacks any evidence) |
| `compliance_issue` | Missing/contradictory Ethics, COI, Data/Code Availability, duplicate submission indicators | `critical`, `major`, `minor` |
| `advisory` | Helpful refinement where current text is not factually wrong or non-compliant | `minor`, `info` (NEVER `critical`) |

---

## 5. Non-Deadlocking Validator Policy (`audit_citation_output.py`)
- **Blocking (`critical_errors[]`, exit `1`)**: ONLY missing/invalid `result.json`, empty `result` or missing/empty `output_contract` path/field, missing/mismatched `case_id` when `case.json` provides one, and unreplaced placeholders (`TODO`, `TBD`, `FIXME`, `lorem ipsum`, `placeholder`, `[insert...`).
- **Advisory (`warnings[]`, exit `0`)**: Quote substring mismatches, page bounds, missing facets, `unable_to_determine` not marked `pending_review`, vague recommendations, or status/uncertainty mismatches. Review warnings thoughtfully without entering retry loops.
