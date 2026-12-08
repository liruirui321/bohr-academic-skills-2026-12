# Synthetic Walkthrough (`product-arena-02-7051d92d`, Writing 02)

> **Notice**: 100% synthetic example (`synthetic_example: true`). Not a formal test case.

## End-to-End Synthetic Flow
1. **Input (`/input/`)**:
   - `materials/draft.md`: Contains Chinglish opener (`"With the rapid development of RNAseq, it have been widely used..."`), term drift (`RNAseq` vs `RNA-Seq`), protected invariants (`Fig. 1`, `n = 30`, `P = 0.015`, `\cite{lee2024}`), tentative hedge (`"may suggest"`), negation scope (`"not all subgroups"`), and a `[LOCKED]` sentence (`-80 °C`).
2. **Audit (`audit_manuscript_polish.py`)**:
   - Extracts all protected invariants per sentence, detects `rnaseq` variant group (`["RNA-Seq", "RNAseq"]`), tags `S001` as `chinglish` and `S002` as `tentative`, marks `S003` as `locked: true`.
3. **Polish & Emit (`audit_manuscript_polish.py --emit-result`)**:
   - Authors `/app/work/polished_manuscript.md` + `/app/work/polish_meta.json`: expands `RNA sequencing (RNA-seq)` on first use, unifies `RNA-seq` across all sentences, fixes grammar, keeps `may suggest` and `not all` intact, preserves `[LOCKED]` verbatim, and emits `conservation_diff` (`all_invariants_conserved: true`) + symmetric `/app/output/result.json`.
4. **Validate (`validate_polish_output.py`)**:
   - Returns `{"valid": true, "strict_fidelity_passed": true, "critical_errors": [], "warnings": []}` (`exit 0`).
