---
name: patent-technical-literature-search
version: 2.0.0
description: >-
  Bilingual (CN+EN) source-bound patent and technical literature search skill
  (challenge-ad3e9357). Auto-discovers patent records, USPTO/WO PDF facsimiles, and
  scientific papers; normalizes patent IDs (application/publication/grant/priority) and
  IPC/CPC classes; builds non-exhaustive observed family links; enforces honest unknown
  current official legal status; retains OCR boundaries; blocks FTO advice; and
  dynamically honors output_contract into /app/output/result.json without validator deadlocks.
---

# Patent & Technical Literature Search / 专利与技术文献检索 (`challenge-ad3e9357`)

Conduct verifiable patent and technical literature search across local patent records, USPTO/WO PDF facsimiles, and scientific comparison papers. Work under `/app/work`, deliver `/app/output/result.json` (with `case_id` and every `output_contract` field), and **never** fabricate live legal status, exhaustive patent families, or FTO/infringement verdicts.

> **Four Core Guarantees / 四大核心准则**
> 1. **号码分清 (Pub/Grant/App Separation)**: Strictly separate `application_number`, `publication_number` (`US...A1`, `WO...A1`, `EP...A1`, `CN...A`), `grant_number` (`US...B2`, `EP...B1`, `CN...B`), and `priority_number`, plus normalized IPC/CPC classes (`H01M50/403`). Never treat `A1` as a grant or conflate priority date with filing date.
> 2. **同族有界 (Bounded Families)**: Cluster only observed priority/application/PCT links (`observed_groups`), explicitly setting `is_exhaustive_family: false` and `equal_claim_scope_assumed: false`. Never merge distinct patents merely sharing keywords.
> 3. **状态诚实 (Honest Legal Status)**: Without a live official registry response for the current query date, set `current_official_legal_status: "unknown"` alongside observed historical status, date, and source.
> 4. **权项锚定与授权分级 (Claim Anchors & Green/Yellow/Red Tiers)**: Anchor claims to `(source_document_id, page, claim_version)` and retain OCR boundaries (`needs_ocr_pages`, `garbled_pages`) in `uncertainties[]`. Never issue FTO/infringement/validity advice or bypass paywalls.

---

## Fast 4-Step Execution Workflow / 四步高效工作流

### Step 1 — Inspect Corpus, Patent IDs, IPC/CPC & OCR Boundaries (`< 1s`)
Run the auto-discovering inspector (checks `/input`, `/app/input`, `./input`, or `cwd`, and tolerates missing `case.json`):
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_patent_corpus.py \
  --out /app/work/patent_corpus_index.json \
  --md-out /app/work/patent_corpus_summary.md
```
Inspect `/app/work/patent_corpus_index.json`:
- `normalized_patents[]`: parsed `{canonical_id, country_code, kind_code, number_role, role_conflict}`.
- `normalized_ipc_cpc[]`: canonical IPC/CPC codes (`section`, `class`, `subclass`, `group`).
- `observed_family_groups[]`: observed priority/application link clusters (`is_exhaustive_family: false`).
- `pdf_documents[]` & `claim_candidates[]`: per-page char counts, `needs_ocr_pages`, `garbled_pages`, and located claim excerpts.
- `legal_status_audit[]`: pre-enforced `current_official_legal_status: "unknown"` when live verification is absent.

---

### Step 2 — Refine Claims, Topic Queries & Authorization Boundaries
Consult [patent-search-playbook.md](references/patent-search-playbook.md) and [patent-number-rules.json](references/patent-number-rules.json), and optionally save `/app/work/patent_notes.json` if you refine `claims_analysis`, `topic_queries`, `technical_literature`, or `evidence`:

| Dimension / 维度 | Required Grounding / 必须满足 | Forbidden / 严格禁止 |
| --- | --- | --- |
| **Numbers & IPC/CPC** | `A1/A2/U1` = `publication`, `B1/B2/C1/U` = `grant` | Labeling `US...A1` as `grant` or `US...B2` as `publication` |
| **Family & Scope** | `is_exhaustive_family: false`, `equal_claim_scope_assumed: false` | Claiming full family or identical claim scope across jurisdictions |
| **Legal Status** | `current_official_legal_status: "unknown"` offline + `observed_date` | Extrapolating `"active/in_force"` from old facsimiles or reposts |
| **Claims & OCR** | `claim_version` (`application`/`granted`/`amended`/`unverified_ocr`), `page >= 1` | Guessing blurred/OCR-failed WO/USPTO facsimile text |
| **Legal Advice** | Objective technical comparison only | `"freedom-to-operate cleared"`, `"does not infringe"`, validity verdicts |

---

### Step 3 — Assemble `/app/output/result.json` & Report (`< 1s`)
Run the builder to emit `/app/output/result.json`, `/app/output/patent_search_report.md`, and dynamically populate **every** field/path in `case.json`'s `output_contract`:
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_patent_output.py \
  --out-dir /app/output
```
Verify `/app/output/result.json` contains `case_id`, `status`, `status_reason`, `result` (`normalized_patents`, `normalized_ipc_cpc`, `family_analysis`, `legal_status_records`, `claims_analysis`, `technical_literature`, `authorization_boundaries`), `evidence[]`, and `uncertainties[]`.

---

### Step 4 — Run Non-Deadlocking Diagnostic Validator (`< 1s`)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_patent_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
- `critical_errors` (causes `exit 1`): missing/invalid `/app/output/result.json`, empty deliverable/`result`, `case_id` mismatch, missing required `output_contract` path file, or `TODO`/`TBD`/`FIXME` placeholders. Fix immediately if non-empty.
- `warnings` (advisory only, `exit 0`): pub/grant conflation, false exhaustive family/equal scope, fabricated live legal status, FTO wording, unflagged OCR boundary, or ungrounded excerpt. Fix genuine warnings once without entering a blocking retry loop.

---

## Authorization Tiers & Degradation / 授权分级与降级策略

| Tier | Source Type | Allowed Output / 允许输出 | Prohibited / 禁止行为 |
| --- | --- | --- | --- |
| `green` | Open official registry / authorized local corpus | Full metadata, IPC/CPC, verbatim claim excerpts | Guessing OCR-failed pages |
| `yellow` | Restricted display / partial secondary metadata | Summary of authorized fields + lag/coverage note | Presenting reposts as live official registry |
| `red` | Paywalled / confidential / login-gated DB | Transparent query formulation + manual access instructions | Scraping, bypassing paywalls, exposing restricted text |

---

## Status Machine, Output Contract & References / 状态机与参考资源

| `status` | Condition | Action |
| --- | --- | --- |
| `success` | All queries/records grounded, zero OCR gaps or missing live checks | Complete `/app/output/result.json` + report |
| `partial` | Offline legal status `"unknown"`, non-exhaustive observed links, or OCR-limited PDF pages | Deliver grounded records cleanly; list gaps in `uncertainties[]` |
| `cannot_determine` | No patent records, PDFs, or papers supplied | Do NOT fabricate patents; report missing inputs |
| `failed` | Input files corrupted/unreadable | Report exact file and error |

- **Output Paths**: `/app/output/result.json` + `/app/output/patent_search_report.md` (plus any custom path in `output_contract`).
- **Dynamic Contract**: `build_patent_output.py` automatically preserves `case_id` and populates every field listed in `case.json`'s `output_contract`.
- **Zero Deadlock**: `validate_patent_output.py` exits `0` when `critical_errors` is empty, reporting domain/style diagnostics in `warnings`.
- **Kind-Code Quick Rule**: `A/A1/A2/A3/U1` -> `publication`; `B/B1/B2/C/C1/U` -> `grant`; `PCT/*`, `US17/*` -> `application`.
- **IPC/CPC Normalization**: Strip whitespace into canonical `SECTION+CLASS+SUBCLASS+MAIN/SUB` (e.g., `H01M 50/403` -> `H01M50/403`).
- **References**: [patent-number-rules.json](references/patent-number-rules.json) | [patent-search-playbook.md](references/patent-search-playbook.md) | [output-schema.json](references/output-schema.json) | [synthetic_walkthrough.md](examples/synthetic_walkthrough.md)
