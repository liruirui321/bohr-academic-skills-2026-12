# 文献原子化知识抽取 | Nanopublication Extractor (`product-arena-09-0e8befd4`, V2)

Source-bound Harbor V2 skill for decomposing scientific literature into atomic Nanopublications (`head`, `assertion`, `provenance`, `pubinfo`) and JSON-LD (`nanopubs.jsonld`).

## What's New in V2
- **Flexible Input Discovery**: `inspect_nanopub_source.py` auto-discovers `/input`, `/app/input`, `./input` (never scanning `Path.cwd()` recursively) and tolerates missing `case.json`.
- **Atomic Statement Splitter**: Abbreviation-safe sentence splitter + compound-clause atomic splitter (`atomic_candidates[]`) with controlled-predicate hints.
- **Verb-Pivot Semantic SPO Extraction**: `build_and_lint_nanopub.py` splits subject/object around relation verbs rather than fixed token counts, and dynamically honors all live `output_contract` fields in `/app/output/result.json`.
- **Non-Deadlocking Nanopub & JSON-LD Validator**: `validate_nanopub_output.py` validates both `result.json` and `nanopubs.jsonld` (`@context`, `@graph`, controlled predicate CURIEs, atomicity lint), separating hard `critical_errors` from advisory `warnings[]`.

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_nanopub_skill.py
```

## Limitations
- Encrypted PDFs or scanned pages without a text layer cannot be decoded without OCR and are reported as `unreadable`/`partial`.
