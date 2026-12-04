# Synthetic Walkthrough (`product-arena-02-7051d92d`, Writing 02)

> **Notice**: 100% synthetic example (`synthetic_example: true`). Not a formal test case.

1. Run `audit_manuscript_polish.py` on a draft containing grammar/Chinglish issues, inconsistent term variants (`RNA-seq` vs `RNAseq`), tentative qualifiers (`may suggest`), LaTeX citation `\cite{lee2024}`, and a `[LOCKED]` sentence.
2. Polish sentences minimally while keeping `may suggest` at tentative strength, normalizing `RNAseq` -> `RNA-seq`, preserving all numbers/units/citations/negation, and recording each sentence edit in `change_log`.
3. Run `build_polish_output.py` and `validate_polish_output.py` (`exit 0`).
