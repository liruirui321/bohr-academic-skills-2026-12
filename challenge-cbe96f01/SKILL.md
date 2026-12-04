---
name: citation-fact-verifier
version: 2.0.0
description: >-
  Bilingual (CN+EN) source-bound citation support, fact reliability, numerical
  consistency, and academic-norm verification skill for challenge-cbe96f01.
  Auto-discovers /input/ or workspace files, builds claim-citation & numeric
  cross-check tables, separates citation presence from semantic support
  (full_support/partial_support/unsupported/unable_to_determine -> pending_review),
  grounds every finding with verbatim locators, and validates output_contract
  without retry deadlocks.
---

# Citation & Fact Verification Protocol | 引用与事实核验规范 (`challenge-cbe96f01`)

**Scope & Red Lines (边界与底线)**:
- Focus strictly on **citation support, source reliability, verbatim evidence localization, numerical/methodological/statistical consistency, argument chain, and academic norms**. Do NOT rewrite/polish the paper or fabricate missing citations, external full text, or unverified numbers.
- **Zero-Fabrication Rule (严禁编造)**: Never guess unprovided external reference content (`unable_to_determine` -> MUST set `verification_status: "pending_review"` / `待复核`). Never extrapolate unreadable/scanned PDF pages.
- **No Retry Bloat (零死循环)**: Run the inspector once, author grounded deliverables once, and run the non-deadlocking auditor once (fix only `critical_errors` if any; inspect advisory `warnings` without looping).

---

## Step 1 — Deterministic Extraction & Cross-Check Pre-Flight | 确定性提取与交叉预检

Run `inspect_citation_case.py` (auto-discovers `/input`, `/app/input`, `./input`, or cwd; tolerates missing `case.json`; uses `pdftotext` + `fitz`/PyMuPDF fallback with hyphenation cleanup):

```bash
python3 -B /skills/weekly-skill/scripts/inspect_citation_case.py
```

Or pass explicit overrides when running in a custom layout (e.g., `--input-dir input --out work/inspection.json`). Read `inspection.json` and `source_index.json` before forming any judgment:
1. **Contract & Materials (输入与契约)**: Check `case_id`, `output_contract`, `review_facets`, and `files` (`extraction_status`, `scanned_pages`). If any PDF is scanned/empty or unreadable, record exact page/file gaps in `uncertainties` and `result.unchecked_items`, and set `status.code` to `"partial"` or `"unable_to_determine"`.
2. **Citation Audit (`citation_audit`)**: Review `orphan_numeric_citations` (`[k]`), `uncited_references`, `author_year_orphan_citations` (`(Smith, 2020)`), `uncited_author_year_refs`, and `.bib` entries (`bib_entries_count`).
3. **Claim-Citation Cross-Check (`claim_citation_cross_check`)**: Inspect pre-linked claims alongside matched bibliography entries, matched local reference excerpts, and `reliability_flags` (`preprint`, `retracted`, `withdrawn`, `erratum_or_corrigendum`).
4. **Numeric Cross-Check (`numeric_cross_check_table`)**: Compare `N/n`, `%`, `p`-values, `CI`s, and units across `Abstract`, `Methods`, `Results`, `Tables`, `Figures`, and `References` (flag `sample_size_mismatch_suspected`).

---

## Step 2 — Six-Facet Audit & Four-State Citation Alignment | 六维核验与四态引用对齐

Read full chunks in `source_index.json` (and raw files when tables/context require closer reading). Cover **all 6 required facets** plus any task-specific `review_facets` from `case.json`/`task.md`:

| Facet (`facet`) | Core Checks (核心核查要点) |
| --- | --- |
| `citation_support` (引用支持) | Separate **"citation exists"** from **"source supports the claim"**:<br>• `full_support`: local source directly supports claim scope, magnitude, and direction.<br>• `partial_support`: source supports only part of claim, or claim over-generalizes / drops boundary conditions (`结论超出引文范围`).<br>• `unsupported`: local source contradicts claim or measures a different entity/endpoint.<br>• `unable_to_determine`: cited external source is absent from inputs -> MUST set `verification_status: "pending_review"` and list in `pending_review_items`. |
| `factual_verification` (事实验证) | Check source reliability tier (peer-reviewed vs unreviewed preprint `bioRxiv`/`medRxiv`/`arXiv`/`SSRN` presented as consensus vs secondary review) and retraction/erratum/version mismatches; verify entities, dates, and cross-section numbers (`N`, `%`, units). |
| `method_design` (方法设计) | Verify cited protocols, baselines, controls, and cohorts match how the manuscript actually implements them. |
| `statistical_reporting` (统计报告) | Cross-check reported `p`-values, CIs, test names, and sample sizes across prose, tables, and captions. |
| `argument_chain` (论证链) | Spot logical leaps, circular citations, ungrounded causal claims (`correlation -> causation`), and cherry-picked comparisons. |
| `academic_norms` (学术规范) | Verify Authorship/CRediT, duplicate publication cues, Data/Code Availability, Ethics/IRB approval, Funding, and Conflict of Interest (COI) statements. |

### High-Frequency Failure Modes (`task.md` 对照表)

| Failure Mode (常见失误) | Required Guardrail (强制处置) |
| --- | --- |
| Confusing valid bibliography entry with claim support | Check semantic alignment in local source text; distinguish `full_support` vs `partial_support` vs `unsupported`. |
| Guessing support for external unprovided citations | Mark `citation_support_verdict: "unable_to_determine"`, `verification_status: "pending_review"`, add to `pending_review_items` & `uncertainties`. |
| Missing retraction / preprint / erratum status | Inspect `source_reliability_cues` & `reliability_flags`; flag retracted core sources as `critical` `factual_error`. |
| Unreproducible or fabricated quotes/locators | Copy `source_quote` verbatim from `source_index.json` with exact `file#P{page}:Sec:{section}:{kind}{index}`. |
| Cross-section numerical contradictions missed | Audit `numeric_cross_check_table` across Abstract, Methods, Results, Tables, and References; quote both conflicting locations. |

---

## Step 3 — Verbatim Grounding, Categorization & Output Contract | 原文定位、四分定性与契约交付

Every item in `result.findings` MUST enforce strict grounding:
- **Exact Locator (`location`)**: `{file, section, page (int or null), paragraph, locator_string}` (copied from `source_index.json`).
- **Verbatim Quote (`source_quote`)**: Exact substring copied from `source_index.json` (never paraphrase inside quotes or alter numbers/citations).
- **Four-Way Category (`category`)**:
  - `factual_error`: verified contradiction with source text, numbers, bibliography, or retraction/erratum notice.
  - `insufficient_evidence`: missing citation, unprovided external source (`unable_to_determine -> pending_review`), or claim exceeding provided evidence.
  - `compliance_issue`: missing or contradictory Ethics/IRB, COI, Data/Code Availability, or authorship/duplicate-submission norm.
  - `advisory`: constructive non-defect improvement suggestion (NEVER assign `critical` severity).
  - `passed`: verified compliant item (may also be summarized in `result.passed_items`).
- **Severity (`severity` + `severity_rationale`)**: `critical` (invalidates primary claim / retracted core source / major data contradiction), `major` (unsupported key claim / over-claim / major norm gap), `minor` (localized typo / orphan citation), `info` (verified advisory).
- **Actionable `recommendation`**: Name the exact target sentence/table/section and specify the concrete correction or missing evidence required.

### Deliverable Output (`/app/output/result.json` + Dynamic `output_contract`)
Write `/app/output/result.json` (or `./output/result.json` locally when `/app` does not exist):
```json
{
  "case_id": "<exact case_id from case.json if present>",
  "result": {
    "summary": {"overall_assessment": "...", "counts_by_category": {}},
    "findings": [],
    "facet_coverage": {
      "factual_verification": "checked|issue_found",
      "citation_support": "checked|issue_found",
      "method_design": "checked|issue_found",
      "statistical_reporting": "checked|issue_found",
      "argument_chain": "checked|issue_found",
      "academic_norms": "checked|issue_found"
    },
    "passed_items": [],
    "pending_review_items": [],
    "unchecked_items": []
  },
  "evidence": [],
  "status": {"code": "success|partial|unable_to_determine", "reason": "..."},
  "uncertainties": [],
  "changes": []
}
```
- **Dynamic `output_contract`**: Inspect `case.json`'s `output_contract` and populate **every required field and every required output path** (e.g., custom `.md`/`.json` report paths) with real content and zero placeholders (`TODO`, `TBD`, `FIXME`, `lorem ipsum`, `placeholder`, `[insert...]`).

---

## Step 4 — Final Sanity Audit | 终检校验

Run the non-deadlocking auditor once to confirm `critical_errors == []` (exit `0`):

```bash
python3 -B /skills/weekly-skill/scripts/audit_citation_output.py
```

- Exit `1` (`critical_errors` non-empty): fix only missing/invalid `result.json`, empty deliverable, `case_id` mismatch, missing `output_contract` path/field, or unreplaced placeholders, then re-run once.
- Exit `0`: inspect `warnings[]` (advisory diagnostics for quote matching, page bounds, or `pending_review` alignment) without retry loops.

References: [citation-verification-playbook.md](references/citation-verification-playbook.md) · [output-schema.json](references/output-schema.json) · [synthetic_walkthrough.md](examples/synthetic_walkthrough.md).
