---
name: literature-auto-classifier
version: 2.0.0
description: >-
  Bilingual (CN+EN) source-bound literature and material auto-classification skill
  (challenge-666fefb0). Auto-discovers files, aliases, version notes, and companion
  metadata; scores controlled taxonomy confidence with deterministic multi-label
  tie-breaking; generates normalized controlled tags (<=6/item); safely renames and
  deduplicates by SHA-256 and version precedence; materializes idempotently with a
  reversible rollback ledger; and dynamically honors output_contract into
  /app/output/result.json without validator deadlocks.
---

# Literature & Material Auto-Classifier / 文献与资料自动分类 (`challenge-666fefb0`)

Organize heterogeneous research libraries (PDFs, preprints, conference papers, supplements, datasets, notes, aliases, and version notes) into clean, reversible hierarchies with grounded metadata. Work under `/app/work`, deliver `/app/output/result.json` (with `case_id` and every `output_contract` field), and **never** fabricate missing authors, years, DOIs, or private Zotero state.

> **Four Core Guarantees / 四大核心准则**
> 1. **真实落地与可回滚 (Real Materialization & Rollback)**: Copy files non-destructively into `/app/work/classified_library` (`{category}/{doc_type}/{year}/{canonical_filename}`), re-verify SHA-256 (`hash_verified: true`), and emit `operations_log[]` + `rollback_plan[]`.
> 2. **受控词表置信度与多标签平局裁决 (Controlled Taxonomy Confidence & Tie-Break)**: Score categories across weighted fields (`title` `3.0`, `metadata/tags` `2.5`, `path` `1.5`, `body` `1.0`), resolve ties deterministically, preserve `secondary_categories[]`, flag low-confidence/ambiguous items (`confidence < 0.45` or `margin < 0.15`), and cap `controlled_tags[]` at `<= 6` tags/item.
> 3. **哈希去重与版本区分 (SHA-256 Dedup & Version Precedence)**: Archive byte-identical duplicates in `_duplicates_archive/` and link logical versions (`published > revised > preprint > supplementary > draft`) without ever overwriting files.
> 4. **缺口与异常诚实披露 (Honest Anomaly Handling)**: Flag zero-byte, corrupt JSON, permission-denied, and scanned-no-text-layer PDFs in `unhandled_or_anomalous_files[]` and `uncertainties[]`; use `{DocType}-{YearOrUndated}-{CleanStem}` when author/title is missing.

---

## Fast 4-Step Execution Workflow / 四步高效工作流

### Step 1 — Scan Batch, Score Taxonomy & Materialize Idempotently (`< 1s`)
Run the auto-discovering classifier (checks `/input`, `/app/input`, `./input`, or `cwd`, and tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/classify_and_organize.py \
  --materialize-dir /app/work/classified_library \
  --out /app/work/classification_analysis.json \
  --md-out /app/work/classification_report.md
```
Inspect `/app/work/classification_analysis.json`:
- `classification_summary`: verify `total_input_files == classified_active_count + duplicate_archived_count + unhandled_or_anomalous_count`.
- `classified_items[]`: `primary_category`, `secondary_categories[]`, `classification_confidence`, `ambiguity_margin`, `tie_break_reason`, `needs_human_confirmation`, `controlled_tags[]` (`<= 6`), `canonical_filename`, `sha256`, and `hash_verified`.
- `version_groups[]`, `unhandled_or_anomalous_files[]`, `operations_log[]`, and `rollback_plan[]`.

---

### Step 2 — Review Ambiguous Items, Version Notes & Lookup Questions
Consult [classification-playbook.md](references/classification-playbook.md) and [controlled-tag-vocab.json](references/controlled-tag-vocab.json). Optionally write `/app/work/classification_notes.json` to answer any supplied `searches`/`questions` (`query_answers`) or adjust `uncertainties[]`:

| Anomaly / 异常情形 | Required Action / 规范处置 | Forbidden / 严格禁止 |
| --- | --- | --- |
| **Missing author / year / DOI** | Fall back to `{DocType}-undated-{CleanStem}` | Inventing missing author, year, or DOI |
| **Multi-topic tie / low margin** | Record `primary_category`, `secondary_categories[]`, `tie_break_reason` | Duplicating active file across folders or hiding ambiguity |
| **Preprint vs published version** | Link in `version_groups[]` (`published` primary, `preprint` archived) | Overwriting or deleting older versions |
| **Zero-byte / corrupt / scanned PDF** | Log in `unhandled_or_anomalous_files[]` & `uncertainties[]`, set `status="partial"` | Silently skipping or fabricating OCR text |
| **Tag explosion** | Canonicalize via synonym map and cap at `<= 6` tags/item | Unbounded free-form tag lists |

---

### Step 3 — Assemble `/app/output/result.json` & Report (`< 1s`)
Run the builder to emit `/app/output/result.json`, `/app/output/classification_report.md`, and dynamically populate **every** field/path in `case.json`'s `output_contract`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_classification_output.py \
  --out-dir /app/output
```
Verify `/app/output/result.json` contains `case_id`, `status`, `status_reason`, `result` (`classification_summary`, `classified_items`, `controlled_tag_index`, `version_groups`, `unhandled_or_anomalous_files`, `operations_log`, `rollback_plan`), `evidence[]`, and `uncertainties[]`.

---

### Step 4 — Run Non-Deadlocking Diagnostic Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_classification_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- `critical_errors` (causes `exit 1`): missing/invalid `/app/output/result.json`, empty deliverable/`result`, `case_id` mismatch, missing required `output_contract` path file, or `TODO`/`TBD`/`FIXME` placeholders. Fix immediately if non-empty.
- `warnings` (advisory only, `exit 0`): batch conservation mismatch, missing `classification_basis`, invalid `sha256`, path collision, `> 6` tags/item, empty `rollback_plan`, fabricated Zotero sync, or ungrounded `verbatim_excerpt`. Review once without looping.

---

## Taxonomy Confidence, Tie-Break & Rollback Rules / 置信度、平局裁决与回滚规则

1. **Field Weights**: `title` (`3.0`) > `companion_metadata/tags` (`2.5`) > `rel_path` (`1.5`) > `body_text` (`1.0`).
2. **Tie-Break Order**: weighted score desc -> strong title/metadata hit count desc -> taxonomy declaration order -> lexical category asc.
3. **Human-Review Flag**: `needs_human_confirmation: true` whenever `classification_confidence < 0.45` or `ambiguity_margin < 0.15`; multi-label candidates are retained in `secondary_categories[]`.
4. **Idempotent Rollback**: Every copied file in `/app/work/classified_library` is re-hashed (`hash_verified: true`) and paired with a `rollback_plan[]` entry mapping `target` back to `original_src` and `sha256`.
5. **Zero Private-State Fabrication**: Never claim live Zotero cloud sync or invent missing original PDFs/authors/DOIs.

---

## Status Machine, Naming Rules & References / 状态机与参考资源

| `status` | Condition | Action |
| --- | --- | --- |
| `success` | All input files classified & materialized cleanly, zero unhandled/anomalous files | Emit complete `/app/output/result.json` + report |
| `partial` | Zero-byte/corrupt/scanned PDFs, unreadable permissions, or low-confidence ties | Deliver grounded items cleanly; set `status="partial"` and log in `uncertainties[]` |
| `cannot_determine` | Empty input batch with no files to classify | Do NOT fabricate records; report empty batch |
| `failed` | Input directory unreadable | Report exact path and error |

- **Naming Template**: `{FirstAuthor}-{Year}-{ShortTitle}.{ext}` (fallback `{DocType}-{YearOrUndated}-{CleanStem}.{ext}`; collision suffix `_{sha256[:8]}`).
- **Version Precedence**: `published` > `revised` > `preprint` > `supplementary` > `draft`; duplicates archived to `_duplicates_archive/`.
- **Zero Deadlock**: `validate_classification_output.py` exits `0` whenever `critical_errors` is empty, reporting style/schema diagnostics in `warnings`.
- **Output Paths**: `/app/output/result.json` + `/app/output/classification_report.md` (and any custom path in `output_contract`).
- **Dynamic Contract**: `build_classification_output.py` automatically preserves `case_id` and populates every field listed in `output_contract`.
- **References**: [classification-playbook.md](references/classification-playbook.md) | [controlled-tag-vocab.json](references/controlled-tag-vocab.json) | [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
