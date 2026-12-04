# 学术论文写作 | Academic Paper Writing (`challenge-308a6fdc`, V2)

Source-bound Harbor V2 skill for drafting and revising editable academic manuscripts with IMRaD section scaffolding, deterministic numeric/DOI/locked-span fact preservation, and dynamic output-contract packaging.

## What's New in V2
- **Flexible Input Discovery**: `audit_and_index_materials.py` and `build_result_contract.py` auto-discover `/input`, `/app/input`, `./input` (never scanning `Path.cwd()` recursively) and tolerate missing `case.json` cleanly.
- **IMRaD Section Scaffold**: Maps supplied `.txt`/`.md`/`.json`/`.csv`/`.bib`/`.tex`/`.docx`/`.pdf` blocks onto `Abstract`..`Declarations` (`grounded_ready` vs. `missing_input`).
- **`< 2s` Fact-Preservation Checker**: `check_fact_preservation.py` verifies numeric/unit claims, DOIs, BibTeX/author-year citations, `[LOCKED]` spans, and observational causal-overclaim guards before contract packaging.
- **Non-Deadlocking Validator**: `validate_writing_output.py` separates hard `critical_errors` (exit 1) from advisory `warnings[]` (exit 0) for fast, clean termination.

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_writing01.py
```

## Limitations
- Scanned PDFs without text layers cannot be decoded without OCR and are surfaced via `parse_warnings` and `partial` status.
