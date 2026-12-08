# 学术论文写作 | Academic Paper Writing (`challenge-308a6fdc`, V2.2)

Zero-dependency Python 3.9+ stdlib skill for drafting and auditing submission-ready IMRaD manuscripts with cross-section numeric/statistical conservation, citation/DOI grounding, `[LOCKED]` span protection, and non-overwriting output-contract assembly.

## Scope & Zero-Dep Architecture
- **Scripts (`scripts/*.py`, stdlib only)**:
  - `audit_and_index_materials.py`: Resilient path discovery (`[explicit, /input, /app/input, ./input, ./materials, .]`), `.txt`/`.md`/`.json`/`.csv`/`.tsv`/`.bib`/`.tex`/`.docx`/`.pdf` indexing, IMRaD scaffold, multi-column table & cross-section drift audit.
  - `check_fact_preservation.py`: Shared statistical (`±`, `%`, `p`, `CI`, `n`, units), DOI/BibTeX/author-year citation, `[LOCKED]` span, and observational causal-overclaim checker.
  - `build_result_contract.py`: Lightweight, non-overwriting contract helper emitting symmetric top-level JSON keys (`case_id`, `deliverable`, `preserved_facts`, `evidence_map`, `evidence`, `change_log`, `status`, `uncertainties`).
  - `validate_writing_output.py`: Non-deadlocking validator separating hard `critical_errors` (`exit 1`) from advisory `warnings[]` (`exit 0`).

## Quality & Efficiency Gains vs. Baseline
- Prevents silent cross-section rounding drift (`84.3%` vs `84%`) and multi-column table mismatches across `Abstract`, `Methods`, `Results`, `Table`, and `Conclusion`.
- Eliminates false `partial` status traps on clean IMRaD manuscripts and avoids rigid stub overwriting of agent-written prose.
- Consolidates shared regexes and path discovery across all 4 scripts (~890L total) with `< 2s` deterministic execution.

## Reproduction Steps
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/test_writing01.py
```

## Limitations
- Scanned PDFs without extractable text layers require OCR and are surfaced via `parse_warnings` and `status.code="partial"`.
