# 阅读批注与知识沉淀 | Reading Annotation & Knowledge Distiller (`challenge-c050aaed`, V2)

Source-bound Harbor V2 skill for distilling multi-document reading annotations, highlights, notes, and OCR fragments into backlink-conserving structured notes, explainable knowledge links, and multi-facet retrieval indexes.

## What's New in V2
- **Flexible Input Discovery**: Auto-discovers `/input`, `/app/input`, `./input` (never scanning `Path.cwd()` recursively) and tolerates missing `case.json`.
- **Direct Quote Anchoring & Multi-Doc Synthesis**: `extract_and_link_annotations.py` anchors every quote to `source_file#L..` (`exact_anchor`/`fuzzy_anchor`/`unanchored_quote`) and clusters cross-doc annotations by shared theme.
- **`< 2s` Synthesis & Contract Packager**: `synthesize_annotations_contract.py` builds `structured_notes`, `knowledge_links`, `retrieval_index`, and `/app/output/result.json` dynamically honoring live `output_contract`.
- **Non-Deadlocking Validator**: `validate_annotation_output.py` separates hard `critical_errors` from advisory `warnings[]` (exit 0).

## Quick Verification
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_annotation_skill.py
```

## Limitations
- Low-OCR annotations (`ocr_confidence < 0.75`) and scanned PDFs without text layers are surfaced as `partial` with explicit `uncertainties[]` rather than silently corrected.
