---
name: reading-annotation-distiller
version: 3.0.0
description: >-
  Source-bound multi-document reading annotation synthesis, verbatim quote anchoring,
  concept canonicalization, and backlink-conserving knowledge card builder (challenge-c050aaed).
---

# 阅读批注与知识沉淀 | Reading Annotation & Knowledge Distiller (`challenge-c050aaed`)

Run this **4-step deterministic pipeline** to distill heterogeneous reading annotations into `/app/output/result.json`, preserving `case_id` and dynamically honoring every field in `output_contract`.

> **Core Integrity Rules (留原锚 · 辩类型 · 归同义 · 守双向)**:
> 1. **Verbatim Span Anchoring**: Verify every quote against source text (`exact_anchor` / `fuzzy_anchor` / `unanchored_quote` across single/multi-line & CJK spans); flag ungrounded quotes in `uncertainties[]` without crashing.
> 2. **4-Category Cards & Concept Merging**: Consolidate notes into `method`, `claim`, `empirical_finding`, `limitation`, canonicalizing synonymous concepts without duplication while keeping distinct file versions (`v1`/`v2`) separate.
> 3. **Bidirectional Backlink Conservation**: Every `A -> B` link in `related_notes` MUST have reciprocal `B <- A` with zero dangling note IDs, typed relations, and substantive `link_rationale`.
> 4. **Contradiction & OCR Transparency**: Surface cross-paper contradictions and version evolutions in `contradictions_and_evolutions[]`; set `status="partial"` when `ocr_confidence < 0.75`, `needs_ocr`, or unanchored quotes exist.

## Step 1 — Extract, Anchor & Canonicalize (~1s)

Auto-discovers `/input`, `/app/input`, `./input` (tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_and_link_annotations.py \
  --out /app/work/annotation_bundle.json \
  --md-out /app/work/annotation_summary.md
```
Inspect `/app/work/annotation_bundle.json` for `document_inventory[]`, `duplicate_groups[]` (SHA-256 deduplication), `anchor_stats`, `canonical_concepts[]`, and `contradictions_and_evolutions[]`.

## Step 2 — Consolidate Knowledge Cards & Contract Deliverable (<1s)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/synthesize_annotations_contract.py \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output
```
Builds `structured_notes[]`, `knowledge_cards[]`, symmetric `knowledge_links[]` + `backlink_conservation`, `retrieval_index`, `evidence[]`, and `/app/output/result.json` honoring live `output_contract`.

## Step 3 — Targeted Polish

Review `/app/output/result.json`: ensure summaries preserve `verbatim_excerpt` anchors, `knowledge_links[]` state concrete cross-note rationales, `status="success"` on clean readable inputs, and `status="partial"` when OCR/unanchored gaps remain.

## Step 4 — Non-Deadlocking Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_annotation_output.py \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`; address any genuine `warnings[]` in at most one pass, then stop cleanly.
- **Exit 1 (`critical_errors` non-empty)**: Only for missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` field/file, or `TODO`/`TBD` placeholder.

## Taxonomy & References

| Field | Allowed Values | Rule |
| --- | --- | --- |
| `annotation_type` | `highlight`, `underline`, `margin_note`, `handwritten_ocr`, `web_clip`, `inline_comment` | Preserve modality |
| `note_category` | `method`, `claim`, `empirical_finding`, `limitation` | Consolidate & backlink |
| `knowledge_links.relation` | `supports`, `contradicts`, `extends`, `refines`, `cites_context`, `depends_on` | Bidirectional & grounded |
| `status` | `success`, `partial`, `cannot_determine`, `failed` | Clean=`success`, gaps=`partial` |

References: [references/annotation-and-link-taxonomy.json](references/annotation-and-link-taxonomy.json), [references/annotation-distillation-playbook.md](references/annotation-distillation-playbook.md), [references/output-schema.json](references/output-schema.json), [references/config-schema.json](references/config-schema.json).

## Fast Execution Guardrails
1. Run `extract_and_link_annotations.py` once to extract, verify verbatim spans, and canonicalize concepts.
2. Run `synthesize_annotations_contract.py` to build 4-category cards, conserved backlinks, and `/app/output/result.json`.
3. Optionally refine note summaries/rationales, then run `validate_annotation_output.py` once.
4. Stop immediately when `valid: true` (`critical_errors == []`); never invent ungrounded quotes or sidecar archives.
