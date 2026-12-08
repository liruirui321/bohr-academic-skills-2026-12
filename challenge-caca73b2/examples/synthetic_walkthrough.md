# Synthetic Walkthrough (`challenge-caca73b2`, Writing 10)

> **Notice**: 100% synthetic example (`synthetic_example: true`). Not a formal test case.

## End-to-End Synthetic Flow
1. **Input (`/input/`)**:
   - `table1.csv`: `high` group (`14.0, 16.0 mg/L`) and `low` group (`10.0, 10.4 mg/L`).
   - `notes.md`: Retrospective observational cohort (`n = 48`), `Fig. 1A` (`mean ± SD`), `P = 0.008` (high dose) vs `P = 0.21` (low dose), prior DOI `10.1000/syn.rd`.
2. **Extract (`extract_data_and_figures.py`)**:
   - Computes exact overall and per-group stats (`high mean = 15.0, sd = 1.4142`; `low mean = 10.2, sd = 0.2828`), extracts `P = 0.008` and `P = 0.21`, flags `observational_or_correlational: true`.
3. **Author Prose & Package (`results_section.md` + `discussion_section.md` + `build_rd_output.py` / `--emit-result`)**:
   - **Results**: Reports both `15.0 mg/L (P = 0.008)` and null low-dose finding `(P = 0.21)` with `Fig. 1A, mean ± SD`, zero speculation.
   - **Discussion**: Compares with `10.1000/syn.rd`, hedges mechanistic hypothesis (`"may reflect"`), states concrete single-center retrospective limitation (`n = 48`).
   - Packages authored prose into symmetric `/app/output/result.json` (see `examples/synthetic_result_sample.json`) with `conservation_diff`.
4. **Validate (`validate_results_discussion.py`)**:
   - Returns `{"valid": true, "strict_fidelity_passed": true, "critical_errors": [], "warnings": []}` (`exit 0`).
