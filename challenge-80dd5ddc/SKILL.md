---
name: research-kb-qa-verifier
version: 2.0.0
description: >-
  Bilingual (CN+EN) source-bound research knowledge-base QA and provenance skill (challenge-80dd5ddc).
  Inventories multi-directory, multi-format local knowledge bases (.md, .txt, .docx, .pdf, .csv,
  .tsv, .json, .yaml) with SHA-256 hashes, readability/permission diagnostics, alias equivalence maps,
  and version-conflict numeric/claim diffs; runs CJK+EN BM25 retrieval; grounds every claim to exact
  file, version, hash, locator, and verbatim excerpt; and enforces honest abstention on missing or
  restricted evidence without fabricating external Zotero or publisher sources.
---

# Research Knowledge-Base QA & Provenance Verifier / 科研知识库问答与证据回链协议 (`challenge-80dd5ddc`)

Execute this **4-step workflow** on local authorized inputs (`/input`, `/app/input`, or `./input`). Write working files under `/app/work` (or `./work`) and final deliverables under `/app/output` (including `result.json` with `case_id` and every `output_contract` field/path). Never fabricate missing KB evidence, private Zotero libraries, or unseen publisher revisions.

---

## Step 1 — Inventory, Multi-Format Parse & CJK+EN Retrieval / 盘点、去重与多语言检索

Run the `< 2s` zero-dependency indexer (auto-discovers `/input`, `case.json`, `task.md`, and `questions*/queries*` files):
```bash
python3 -B /skills/weekly-skill/scripts/index_and_query_kb.py \
  --input-dir /input \
  --out /app/work/kb_index.json \
  --md-out /app/work/kb_report.md
```
*(When running outside `/input`, omit `--input-dir` or pass the workspace input path; `--out` defaults to `/app/work/kb_index.json` or `./kb_index.json`.)*

Inspect `/app/work/kb_index.json` for:
1. **Contract & Questions / 契约与问题清单**: `case_id`, `output_contract`, and all extracted `retrieved_candidates[]`.
2. **Six KB Dimensions / 六维盘点基础**:
   - `file_type`, `size_bytes`, `sha256_prefix`, `path`, `read_status`, `version_tag`, `family_key`.
   - `boundary_diagnostics`: exact lists of `unreadable_or_restricted`, `needs_ocr`, `encrypted`, and `empty_or_parse_error` files.
3. **Deduplication & Equivalence / 去重与别名映射**:
   - `duplicate_groups[]` (exact SHA-256 duplicates) and `alias_equivalence_map[]` (canonical path + aliases + equivalence type).
   - Never silently drop aliases or historical files; map citations back to the canonical or explicitly cited path + `sha256_prefix`.

---

## Step 2 — Verify Originals & Reconcile Version Conflicts / 原文核验与版本冲突对账

Before drafting any answer:
1. **Read Source Files Directly / 直接核对源文件**:
   - Use candidate locators (`line=A-B`, `section=...; line=A-B`, `page=N`, `para=A-B`, `row=A-B`) in `retrieved_candidates[].top_passages` and inspect the actual files under `/input`.
   - **Strict Readability Boundary**: Never treat `unreadable_permission`, `encrypted`, or `needs_ocr` files as read or guess their contents. If a question depends on them, record `answer_status: "unreadable_or_restricted"` and name the exact blocked file(s).
2. **Diff Multi-Version Families / 核对多版本数值与论断差异**:
   - Check `version_families[]` (`has_conflict`, `numeric_diffs[]`, `claim_diffs[]`) across `draft`, `v1`, `v2`, `revised`, `amended`, `final`, etc.
   - If versions disagree on numbers, parameters, dates, or claims (`cross_version_conflict_detected: true`):
     - Present **both** versions explicitly with their `source_file`, `version_tag`, `sha256_prefix`, and `locator`.
     - Unless `case.json` or `task.md` specifies an authoritative precedence rule, set `answer_status: "conflicting_sources"` and log `version_conflict` in `uncertainties[]`.

---

## Step 3 — Answer with Provenance or Strict Abstention / 证据回链作答与诚实拒答

For every question in `result.qa_answers[]`, assign `answer_status` from [uncertainty-taxonomy.json](references/uncertainty-taxonomy.json):
- `supported` — unambiguous evidence in readable local KB files.
- `partially_supported` — part of the question is answered; missing aspect is explicitly noted.
- `conflicting_sources` — multiple versions or files disagree without a resolved precedence rule.
- `insufficient_evidence_in_kb` — local KB lacks supporting facts (`likely_unanswerable_in_kb: true` and verified absent in source files).
- `unreadable_or_restricted` — relevant file is `unreadable_permission`, `encrypted`, or `needs_ocr`.

**Mandatory Rules / 硬性红线**:
- Every `supported` / `partially_supported` / `conflicting_sources` item MUST include `citations[]` with `source_file`, `version_tag`, `sha256_prefix`, `locator`, and exact `verbatim_excerpt` copied verbatim from the source.
- Every `insufficient_evidence_in_kb`, `unreadable_or_restricted`, `partially_supported`, or `conflicting_sources` item MUST include a concrete `missing_evidence_note` stating exactly what fact, document, permission, or sign-off is missing, AND a matching entry in top-level `uncertainties[]`.
- **Zero Fabrication / 严禁补造**: Never invent instrument IDs, unpublished revisions, or claims from private Zotero/external portals.

---

## Step 4 — Assemble Deliverables & Run Non-Deadlocking Validation / 组装交付物与非死锁校验

Write `/app/output/result.json` (plus any extra files required by `case.json`'s `output_contract`) following [output-schema.json](references/output-schema.json):
- `case_id` (matching `case.json` when provided)
- `status` (`success` | `partial` | `cannot_determine` | `failed`) and honest `status_reason`
- `result`: `file_inventory`, `duplicate_groups`, `alias_equivalence_map`, `version_families`, `boundary_diagnostics`, `qa_answers`
- `evidence[]`: top-level evidence records (`element_id`, `source_document_id`, `locator`, `verbatim_excerpt`)
- `uncertainties[]`: explicit gaps, conflicts, permissions, and `local_kb_boundary` notes

Run the non-deadlocking validator once before finishing:
```bash
python3 -B /skills/weekly-skill/scripts/validate_kb_qa_output.py \
  --case-json /input/case.json \
  --index-json /app/work/kb_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- **Exit 1 (`critical_errors` non-empty)**: Fix only real deliverable blockers (missing/invalid `result.json`, empty `result` or missing `output_contract` path/field, `case_id` mismatch, or unreplaced `TODO`/`TBD`/`FIXME`/placeholder tokens).
- **Exit 0 with `warnings[]`**: Review advisory diagnostics (citation excerpt matching, inventory completeness, gap notes) and polish once if clearly actionable — do **not** spin in script-retry loops.

---

## Failure-Mode & Boundary Guardrails / 常见失效与边界对照表

| Failure Mode / 常见失效 | Detection Signal / 识别信号 | Required Action / 处置动作 |
| --- | --- | --- |
| CJK query misses Chinese docs / 中文检索漏召回 | Chinese terms in question | Indexer emits CJK bigrams + unigrams automatically; inspect `top_passages` |
| Unverified version overwrite / 版本默默覆盖 | `has_conflict: true` in `version_families[]` | Cite both `v1`/`v2` (`sha256_prefix` + `locator`), flag `version_conflict` |
| Duplicate alias double-count / 重复副本混算 | `duplicate_groups[]` / `alias_equivalence_map[]` | Link aliases to canonical file; preserve all paths in inventory |
| Guesswork on missing evidence / 无据硬答 | `likely_unanswerable_in_kb: true` | Set `insufficient_evidence_in_kb` + concrete `missing_evidence_note` |
| Guessing blocked/scanned files / 猜测受限文件 | `unreadable_or_restricted` / `needs_ocr` / `encrypted` | Set `unreadable_or_restricted` + name blocked files; never invent content |
| External Zotero/URL backfill / 外部脑补补全 | Question asks for unseen external source | State `local_kb_boundary` limitation honestly in `uncertainties[]` |

Detailed rules: [kb-qa-playbook.md](references/kb-qa-playbook.md) | Status codes: [uncertainty-taxonomy.json](references/uncertainty-taxonomy.json) | Config: [config-schema.json](references/config-schema.json)
