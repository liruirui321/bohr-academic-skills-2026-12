---
name: reading-annotation-distiller
version: 1.0.0
description: >-
  Anchor-preserving reading annotation extraction and knowledge distillation skill (challenge-c050aaed).
  Extracts highlights, underlines, margin notes, handwritten OCR marks, and web clips across PDF,
  XFDF, Markdown, CSV, and JSON sources while preserving exact page/coordinate anchors, color/tag
  semantics, SHA-256 file hashes, and document version lineage; structures notes with verifiable
  annotation backlinks; builds explainable typed knowledge links (blocking naive keyword-overlap
  edges); and creates a multi-facet retrieval index with honest OCR/encryption/version caveats.
---

# Reading Annotation & Knowledge Distiller (`challenge-c050aaed`)

Follow this 5-step protocol for every case (`/input/case.json`, `/input/task.md`, and local reading materials, PDFs, XFDF/JSON annotation exports, OCR sidecars, or notes). Work under `/app/work`, write final deliverables to `/app/output` (including `result.json` with `case_id` and all `output_contract` fields), and never fabricate missing anchors, OCR text, or ungrounded knowledge links.

---

## Step 1 — Inventory Sources, Versions, Hashes & Annotations

Run the zero-dependency annotation extractor and linker first:
```bash
python3 -B /skills/weekly-skill/scripts/extract_and_link_annotations.py \
  --input-dir /input \
  --out /app/work/annotation_bundle.json \
  --md-out /app/work/annotation_report.md
```
Confirm from `/app/work/annotation_bundle.json`:
- `case_id`, `output_contract`, file inventory with SHA-256 hashes, duplicate files, and version families (`v1`, `v2`, etc.).
- Extracted annotations with preserved `annotation_type` (`highlight`, `underline`, `margin_note`, `handwritten_ocr`, `web_clip`, `inline_comment`), `color_or_tag`, `page` (>= 1), and `anchor_locator`.
- Any encrypted, scanned (`needs_ocr`), or low-OCR-confidence (`ocr_confidence < 0.75`) items.

---

## Step 2 — Preserve Annotation Anchors, Types & Color Semantics

1. Never flatten distinct `annotation_type` or `color_or_tag` labels into one generic bucket—preserve their domain semantics (e.g., `red_limitation`, `blue_method`, `yellow_finding`).
2. Keep annotations tied to the exact `source_file`, `sha256_prefix`, `version_tag`, `page`, and `anchor_locator` (`bbox` or `line_span`).
3. When duplicate downloads or multi-version copies exist, merge only exact SHA-256 duplicates; keep cross-version annotations separated by `version_tag` and flag anchor drift in `uncertainties[]`.

---

## Step 3 — Distill Structured Notes with Explicit Backlinks

Convert extracted annotations into `structured_notes[]`, where each note specifies:
- `note_id`, `note_category` (`question`, `method`, `finding`, `reusable_takeaway`, `open_doubt`)
- `summary`, `source_annotation_ids[]` (must map to actual IDs in `extracted_annotations[]`)
- `verbatim_excerpt` copied directly from the annotated span or source text

---

## Step 4 — Build Explainable Knowledge Links & Retrieval Index

1. Create `knowledge_links[]` connecting notes, documents, methods, or entities using typed relations from [annotation-and-link-taxonomy.json](references/annotation-and-link-taxonomy.json) (`supports`, `contradicts`, `extends`, `uses_method`, `same_dataset`, `pending_verification`).
2. Every link must include a non-empty `link_rationale` and `evidence_span`—**never link two notes solely because they share a surface keyword**.
3. Build `retrieval_index` supporting lookup by `topics`, `tags`, `entities`, `source_files`, and `years`, and assemble `/app/output/result.json`.

---

## Step 5 — Run 10-Point Deterministic Validation Before Delivery

```bash
python3 -B /skills/weekly-skill/scripts/validate_annotation_output.py \
  --case-json /input/case.json \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
Resolve any non-zero exit (broken annotation anchor, flattened type/color, note missing annotation backlink, unexplainable keyword-only link, ungrounded `verbatim_excerpt`, low-OCR honesty omission, or placeholder text) until exit code `0`.

For anchor alignment and cross-version merging rules, read [annotation-distillation-playbook.md](references/annotation-distillation-playbook.md).
