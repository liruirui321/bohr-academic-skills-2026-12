---
name: reading-annotation-distiller
version: 2.0.0
description: >-
  Source-bound multi-document reading annotation synthesis, direct quote anchoring, and
  knowledge distillation skill (challenge-c050aaed, V2). Auto-discovers /input or workspace
  files, preserves typed annotations without flattening, anchors quotes to exact source
  file/page/line locators, clusters multi-doc themes into explainable knowledge links, and
  packages /app/output/result.json honoring live output_contract with non-deadlocking validation.
---

# 阅读批注与知识沉淀 | Reading Annotation & Knowledge Distiller (`challenge-c050aaed` V2)

Follow this **4-step deterministic pipeline** to distill heterogeneous reading annotations into structured, backlink-conserving knowledge at **`/app/output/result.json`**, preserving `case_id` and dynamically honoring every field in the live `output_contract`.

> **Core Integrity Rules / 核心底线 (留原锚 · 辩类型 · 可解释 · 诚实标)**:
> 1. **不扁平化批注类型 (Preserve Typed Annotations)**: Keep `highlight`, `underline`, `margin_note`, `handwritten_ocr`, `web_clip`, and `inline_comment` distinct—never collapse all annotations into `"highlight"`.
> 2. **原文直引锚定 (Direct Quote Anchoring)**: Anchor every quote and note to its exact `source_file`, `page` (>= 1), `anchor_locator`, and `verified_source_locator` (`file#L..`).
> 3. **可解释关联 (Explainable Knowledge Links)**: Link cross-document notes using typed relations (`supports`, `contradicts`, `extends`, `refines`, `cites_context`, `depends_on`) with substantive `link_rationale` + `evidence_span`—never bare keyword overlap.
> 4. **低置信度诚实标注 (Honest OCR & Version Provenance)**: Compute SHA-256 prefixes and `version_tag` (`v1`/`v2`/`draft`/`final`), deduplicate identical hashes transparently, and flag `ocr_confidence < 0.75` or `needs_ocr` PDFs in `uncertainties[]`.

---

## Step 1 — Auto-Discover Inputs, Anchor Quotes & Synthesize Clusters (~1s)

Run the V2 extractor & multi-doc synthesizer (auto-discovers `/input`, `/app/input`, `./input`; tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_and_link_annotations.py \
  --out /app/work/annotation_bundle.json \
  --md-out /app/work/annotation_summary.md
```
Inspect `/app/work/annotation_bundle.json`:
- `case_id` & live `output_contract` fields/files;
- `document_inventory[]` & `duplicate_groups[]` (SHA-256 deduplication across versions);
- `extracted_annotations[]` with `anchor_verification` (`exact_anchor` / `fuzzy_anchor` / `unanchored_quote`) and `verified_source_locator`;
- `multi_doc_synthesis` (`topic_clusters` + `candidate_links`) and `low_ocr_annotation_ids[]`.

---

## Step 2 — Build Structured Notes, Backlinks & Contract Deliverable (<1s)

Run the `<1s` synthesis & dynamic contract packager:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/synthesize_annotations_contract.py \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output
```
This deterministic step:
- Converts every annotation into `structured_notes[]` (`finding`, `argument`, `methodology_note`, `critique`, `open_doubt`, `action_item`) with strict `source_annotation_ids[]` backlinks.
- Populates `knowledge_links[]` with non-trivial `link_rationale`, `retrieval_index` (`by_topic`, `by_tag`, `by_source`, `by_type`), `evidence[]`, and `uncertainties[]`.
- Writes `/app/output/result.json` honoring `case_id` and every `output_contract` key/file.

---

## Step 3 — Enrich Notes & Synthesis Rationales (Targeted Polish)

Review `/app/output/result.json` and refine where needed:
1. Upgrade generic summaries in `structured_notes[]` into crisp academic takeaways while keeping `verbatim_excerpt` anchored to the source.
2. Confirm `knowledge_links[]` articulate *why* Note A supports/contradicts/extends Note B across documents.
3. Verify `retrieval_index` cleanly separates topics, tags, sources, and annotation types, and ensure `status = "partial"` when low-OCR or unanchored gaps remain.

---

## Step 4 — Non-Deadlocking Validation & Clean Termination

Run the V2 validator once after finalizing `/app/output/result.json`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_annotation_output.py \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 0 (`valid: true`)**: Zero `critical_errors`. Check `warnings[]`—fix any genuine backlink or rationale issue in **at most one edit pass**, then finish cleanly.
- **Exit 1 (`critical_errors` non-empty)**: Only fires for missing/invalid `result.json`, empty deliverable, `case_id` mismatch (when present), missing `output_contract` field/file, or unreplaced placeholder (`TODO`/`TBD`). Fix and re-run once.

---

## Taxonomy, Anchor Verification & Status Reference

| Category | Allowed Values | Integrity Rule |
| --- | --- | --- |
| `annotation_type` | `highlight`, `underline`, `margin_note`, `handwritten_ocr`, `web_clip`, `inline_comment` | Preserve original modality |
| `note_category` | `finding`, `argument`, `methodology_note`, `critique`, `open_doubt`, `action_item` | Must backlink `source_annotation_ids[]` |
| `knowledge_links.relation` | `supports`, `contradicts`, `extends`, `refines`, `cites_context`, `depends_on` | Require concrete rationale + `evidence_span` |
| `anchor_verification` | `exact_anchor`, `fuzzy_anchor`, `unanchored_quote` | Flag unanchored quotes in `uncertainties[]` |

### Status Machine & Failure Handling / 状态机与异常处理
- **`success`**: All readable documents anchored, backlinks intact, zero low-OCR flags.
- **`partial`**: Low-OCR annotations (`ocr_confidence < 0.75`), scanned `needs_ocr` PDFs, or unanchored quotes present (must populate `uncertainties[]`).
- **`cannot_determine` / `failed`**: Empty or corrupted source bundle; report exact file path and SHA-256 hash.
- **Dynamic `output_contract`**: Always emit `/app/output/result.json` and mirror every key requested in `case.json["output_contract"]` (`deliverable`, `result`, `evidence`, `status`, `uncertainties`, or file paths).
- **Duplicate Hash Hygiene**: When identical SHA-256 files appear across folders (`duplicate_groups[]`), preserve version tags (`v1`/`v2`/`draft`/`final`) without silently discarding provenance.
- References: [references/annotation-and-link-taxonomy.json](references/annotation-and-link-taxonomy.json), [references/annotation-distillation-playbook.md](references/annotation-distillation-playbook.md), [references/output-schema.json](references/output-schema.json), [references/config-schema.json](references/config-schema.json).

---

## Fast Execution Guardrails / 高效执行约束
1. Run `extract_and_link_annotations.py` once to extract, anchor, and cluster annotations.
2. Run `synthesize_annotations_contract.py` to build `/app/output/result.json` honoring live `output_contract`.
3. Optionally refine note summaries/rationales, then run `validate_annotation_output.py` once.
4. Stop immediately when `valid: true` (`critical_errors == []`) rather than looping on cosmetic warnings.
