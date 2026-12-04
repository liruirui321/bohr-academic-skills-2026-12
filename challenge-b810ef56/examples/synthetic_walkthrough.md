# Synthetic Walkthrough (`challenge-b810ef56`, Writing 05)

> **Notice**: 100% synthetic example (`synthetic_example: true`). Not a formal test case.

1. Run `extract_evidence_corpus.py` on `/input` containing `paper_a.md` (observational cohort, `n = 42`, DOI `10.1000/syn.a`) and `paper_b.md` (contradicting RCT, `n = 110`, DOI `10.1000/syn.b`).
2. Decompose into atomic claims `C01` and `C02`, copy verbatim excerpts into `evidence_table`, grade `C01` as `Low` (observational) and `C02` as `Moderate` (conflicting trial), and draft calibrated prose explicitly contrasting `paper_a` and `paper_b`.
3. Assemble with `build_evidence_deliverable.py` and validate with `verify_claim_grounding.py` (`exit 0`).
