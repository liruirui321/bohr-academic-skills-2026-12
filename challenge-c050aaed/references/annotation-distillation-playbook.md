# Reading Annotation & Knowledge Distillation Playbook (`challenge-c050aaed`)

## 1. Anchor & Type Fidelity Rules
- Every annotation in `extracted_annotations[]` must retain:
  - `annotation_id`, `source_file`, `sha256_prefix`, `version_tag`
  - `page` (1-indexed integer >= 1) and `anchor_locator` (`bbox`, `line_span`, or section locator)
  - `annotation_type` (`highlight`, `underline`, `margin_note`, `handwritten_ocr`, `web_clip`, `inline_comment`)
  - `color_or_tag` (e.g., `yellow_finding`, `blue_method`, `red_doubt`, `green_citation`)
- Never collapse distinct types or colors into `"note"` when source metadata distinguishes them.

## 2. Version Separation & Deduplication
- Exact SHA-256 duplicates are consolidated into one canonical `source_file` while listing all aliases.
- Different versions (`v1` vs `v2` / `draft` vs `final`) keep separate `version_tag` bindings so page anchors never drift across revisions.

## 3. Explainable Knowledge Linking
- Links in `knowledge_links[]` must use typed predicates (`supports`, `contradicts`, `extends`, `uses_method`, `same_dataset`, `pending_verification`) and carry a concrete `link_rationale` grounded in source evidence.
- Bare keyword-overlap links (e.g., `"both mention catalyst"`) are invalid.
