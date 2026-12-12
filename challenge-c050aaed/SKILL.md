---
name: reading-annotation-distiller
version: 3.1.0
description: >-
  Source-bound multi-document reading annotation synthesis, verbatim quote anchoring,
  BibTeX/JSONL/CSV/XFDF/MD ingestion, concept canonicalization, query ranking, and
  backlink-conserving knowledge card builder (challenge-c050aaed).
---

# Reading Annotation & Knowledge Distiller (`challenge-c050aaed`)

Execute this **4-step deterministic pipeline** to distill heterogeneous reading annotations and literature metadata into `/app/output/result.json`, preserving `case_id` and `output_contract`.

> **Core Integrity Rules (留原锚 · 辩类型 · 归同义 · 守双向)**:
> 1. **Verbatim Span Anchoring**: Verify every quote against source text (`exact_anchor` / `fuzzy_anchor` / `unanchored_quote` across single/multi-line & CJK spans); flag ungrounded quotes and numeric mismatches in `uncertainties[]`.
> 2. **4-Category Cards & Concept Merging**: Consolidate notes into `method`, `claim`, `empirical_finding`, `limitation`, canonicalizing synonymous concepts while keeping distinct file versions (`v1`/`v2`) separate.
> 3. **Bidirectional Backlink Conservation**: Every `A -> B` link in `related_notes` MUST have reciprocal `B <- A` with zero dangling note IDs, typed relations, and substantive `link_rationale`.
> 4. **Contradiction & Corrupt/OCR Guards**: Surface cross-paper contradictions and version evolutions; set `status="partial"` on `ocr_confidence < 0.75`, `needs_ocr`, unanchored quotes, or `parse_warnings`.

## Step 1 — Dotfile-Safe Extraction, Anchoring & Query Ranking

Auto-discovers `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping dotfiles (`.DS_Store`, `._*`) and ingesting `.json`/`.jsonl`/`.bib`/`.csv`/`.tsv`/`.xfdf`/`.md`/`.pdf`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_and_link_annotations.py \
  --out /app/work/annotation_bundle.json \
  --md-out /app/work/annotation_summary.md
```
Inspect `document_inventory[]`, `duplicate_groups[]` (SHA-256), `anchor_stats`, `canonical_concepts[]`, `contradictions_and_evolutions[]`, `parse_warnings[]`, and `retrieval_index.query_rankings`.

## Step 2 — Consolidate Knowledge Cards & Contract Deliverable

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/synthesize_annotations_contract.py \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output
```
Builds `structured_notes[]`, `knowledge_cards[]`, symmetric `knowledge_links[]` + `backlink_conservation`, `retrieval_index`, `evidence[]`, and `/app/output/result.json` honoring `output_contract`.

## Step 3 — Targeted Provenance Polish

Confirm `/app/output/result.json` preserves `verbatim_excerpt` anchors, substantive `link_rationale`, `status="success"` on clean readable inputs, and `status="partial"` when OCR/unanchored/parse gaps remain. Keep scratch files in `/app/work/`, never `/app/output/`.

## Step 4 — Non-Deadlocking Validation

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_annotation_output.py \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit `0` (`valid: true`)**: Zero `critical_errors`; address genuine `warnings[]` once and finish.
- **Exit `1` (`critical_errors`)**: Missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` field/file, dangling/asymmetric backlinks, or `TODO`/`TBD` placeholder.

## Taxonomy & References

| Field | Allowed Values | Rule |
| --- | --- | --- |
| `annotation_type` | `highlight`, `underline`, `margin_note`, `handwritten_ocr`, `web_clip`, `inline_comment` | Preserve modality |
| `note_category` | `method`, `claim`, `empirical_finding`, `limitation` | Consolidate & backlink |
| `knowledge_links.relation` | `supports`, `contradicts`, `extends`, `refines`, `cites_context`, `depends_on` | Bidirectional & grounded |
| `status` | `success`, `partial`, `cannot_determine`, `failed` | Clean=`success`, gaps=`partial` |

References: [annotation-and-link-taxonomy.json](references/annotation-and-link-taxonomy.json), [annotation-distillation-playbook.md](references/annotation-distillation-playbook.md), [output-schema.json](references/output-schema.json), [config-schema.json](references/config-schema.json).

## Fast Execution Guardrails
1. Keep scratch JSON/MD bundles in `/app/work/`, never emit unrequested sidecars in `/app/output/`.
2. Stop immediately when `validate_annotation_output.py` returns `valid: true` (`critical_errors == []`).
