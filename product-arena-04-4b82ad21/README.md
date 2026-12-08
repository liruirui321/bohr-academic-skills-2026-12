# Introduction & Related Work Writer (`product-arena-04-4b82ad21`, V2.2)

Zero-dependency Python 3.9+ stdlib skill for **写作08｜引言与相关工作写作**, enforcing CARS 3-move Introductions, axis-organized Related Work with explicit method tradeoffs, bidirectional gap-to-contribution traceability, and strict citation/DOI grounding.

## Scope & Zero-Dep Architecture
- **Scripts (`scripts/*.py`, stdlib only)**:
  - `audit_intro_materials.py`: Resilient input discovery (`[explicit, /input, /app/input, ./input, ./materials, .]`), `.bib`/`.ris`/`.json`/`.md`/`.tex`/`.docx`/`.pdf` ingestion, CARS 3-move scaffold, 5-axis comparison matrix, thematic clustering, and cliché/laundry-list/superlative/dangling-key detection.
  - `validate_intro_output.py`: Non-deadlocking validator enforcing fatal checks (`exit 1` on missing/invalid `result.json`, `case_id` mismatch, empty deliverable, missing contract files, placeholders, or hallucinated citation keys) and advisory quality warnings (`exit 0`).
- **References & Examples**: `references/intro-playbook.md`, `references/cliche-and-structure-rules.json`, `references/config-schema.json`, `references/output-schema.json`, `examples/synthetic_walkthrough.md`, `examples/synthetic_result_sample.json`.

## Quality & Efficiency Gains vs. Baseline
- Eliminates `/input` hardcoding crashes across `/app/input`, `./input`, and `./materials` environments and ingests standalone `.json`/`.ris`/`.docx` reference bundles.
- Replaces chronological *"Smith (2020) did X. Jones (2021) did Y."* summaries with multi-axis comparative tradeoff synthesis (`problem_setting`, `method_route`, `dataset_or_domain`, `evaluation_metric`, `limitation`) and bidirectional gap-to-contribution mapping.
- Prevents fabricated DOIs, citation keys, and unsupported novelty superlatives while keeping symmetric top-level JSON schemas (`status="success"`, `uncertainties=[]` on clean cases).

## Reproduction Steps
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/test_intro_skill.py
```

## Limitations
- Scanned PDFs lacking extractable text layers require OCR and are surfaced via `unreadable_files` and `status="partial"`.
