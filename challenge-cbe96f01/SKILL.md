---
name: citation-fact-verifier
version: 1.0.0
description: >-
  Source-bound citation support, fact reliability, numerical consistency, and
  academic norm verification skill (challenge-cbe96f01). Distinguishes citation
  presence from semantic support (full/partial/unsupported/unable_to_determine),
  pinpoints verbatim file/page/section/paragraph locators, separates factual
  errors from insufficient evidence, compliance issues, and advisories, marks
  unconfirmed items as pending_review, and audits output against raw sources.
---

# Citation & Fact Verification Protocol (`challenge-cbe96f01`)

Follow this 4-step evidence-bound workflow for every case (`/input/case.json`, `/input/task.md`, and raw manuscript/reference materials such as `.pdf`, `.docx`, `.txt`, `.md`, `.bib`, `.tex`, `.json`, `.csv`). Never fabricate missing citations, external full text, or unverified source quotes.

---

## Step 1 — Deterministic Source Extraction & Structural Pre-Flight

Run the zero-dependency inspector into `/app/work/inspection.json` and `/app/work/source_index.json`:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_citation_case.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json
```
Inspect the output before making any judgment:
- Verify `case_id`, `output_contract` requirements, and discovered material files.
- Check `extraction_status` for every file (especially PDFs): if a PDF is scanned/image-only (`scanned_pages` non-empty) or unreadable, record the exact page/file gap into `uncertainties` and `unchecked_items`—never extrapolate unreadable text.
- Review automated cues in `inspection.json`:
  - `citation_audit`: orphan in-text citations, uncited bibliography entries, numbering gaps, author-year mismatches.
  - `source_reliability_cues`: preprint servers (`bioRxiv`, `medRxiv`, `arXiv`, `SSRN`), retraction/erratum markers (`RETRACTED`, `Erratum`, `Corrigendum`, `Withdrawn`), secondary-citation chains.
  - `numeric_mentions_by_section`: sample sizes (`N`/`n`), percentages, and statistical figures across Abstract, Methods, Results, Tables, and Figure captions.
  - `norms_cues`: Data/Code Availability, Ethics/IRB, Conflict of Interest, Funding, and Author Contribution statements.

---

## Step 2 — Six-Facet Verification & Four-State Citation Alignment

Read the full indexed text in `/app/work/source_index.json` (and raw files if tables/figures need closer inspection). Evaluate **all 6 required facets** plus task-specific `review_facets` from `case.json`/`task.md`:

1. **`citation_support` (引用支持判定)**:
   - Separate **"citation exists in bibliography"** from **"cited source actually supports the specific claim"**.
   - Assign `citation_support_verdict` strictly from:
     - `full_support`: provided reference/excerpt directly supports claim scope, direction, and conditions.
     - `partial_support`: reference supports part of the claim, or claim over-generalizes / drops boundary conditions (`结论超出引文范围`).
     - `unsupported`: provided reference text contradicts the claim or addresses an unrelated quantity/entity.
     - `unable_to_determine`: cited external source text is not provided in `/input/` and cannot be verified offline—MUST set `verification_status: "pending_review"` (`待复核`) and never guess support!
2. **`factual_verification` (事实来源与数值核验)**:
   - Verify source tier/publication state (preprint cited as settled peer-reviewed consensus, retracted/corrected work cited without notice, version mismatch).
   - Cross-check numbers, sample sizes, units, percentages, and direction of effect across Abstract, Body, Tables, and Captions.
3. **`method_design` (方法设计一致性)**:
   - Check whether cited methods/protocols match how the manuscript actually applies them (e.g., altered parameters, mismatched organism/cohort/baseline).
4. **`statistical_reporting` (统计报告一致性)**:
   - Check whether reported statistical claims (p-values, CIs, sample sizes, significance claims) match cited tables/figures/text without contradiction.
5. **`argument_chain` (论证链完整性)**:
   - Identify logical leaps, circular citations, overgeneralization from narrow cited cases, and ungrounded causal phrasing.
6. **`academic_norms` (学术规范核查)**:
   - Check authorship/attribution accuracy, duplicate-publication/self-citation anomalies, Data/Code availability, Ethics/IRB approval, and COI declarations.

---

## Step 3 — Strict Categorization, Locator Grounding & Severity Calibration

Every item in `result.findings` MUST obey:
- **Exact Locator**: `location` must include `file`, `section`, `page` (if paginated), `paragraph` (or `table`/`figure`), and `locator_string` (e.g., `manuscript.pdf#P3:Sec:Results:Para2`).
- **Verbatim Quote**: `source_quote` must be an exact substring copied from `/app/work/source_index.json` (never paraphrased inside quotes).
- **Four-Way Category Separation**:
  - `factual_error`: verified contradiction with source text, numbers, bibliography, or known retraction/erratum notice in materials.
  - `insufficient_evidence`: missing citation, unprovided external source (`unable_to_determine` -> `pending_review`), or claim exceeding provided evidence.
  - `compliance_issue`: missing/contradictory Ethics, COI, Data/Code Availability, or reporting norm breach.
  - `advisory`: non-defective improvement suggestion (cannot be assigned `critical` severity).
- **Severity Calibration** (justify every severity in `severity_rationale`):
  - `critical`: invalidates primary claim, fabricates/contradicts data or retracted source, or core metric mismatch.
  - `major`: unsupported key secondary claim, over-claim beyond citation, missing essential control/citation, major norm omission.
  - `minor`: localized orphan citation, minor numbering/year typo, non-central clarity gap.
  - `info`: verified advisory note.
- **Actionable Recommendation**: specify the exact sentence/target to revise, what evidence/citation to supply, or how to narrow the claim.

Write `/app/output/result.json` (and `/app/output/review_report.md` if helpful or requested by `output_contract`) with unified keys `case_id`, `result`, `evidence`, `status`, `uncertainties`, `changes`, plus all `output_contract` fields from `case.json`.

---

## Step 4 — Deterministic Grounding & Contract Audit

Run the zero-dependency auditor until exit code `0`:
```bash
python3 -B /skills/weekly-skill/scripts/audit_citation_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Fix any flagged failure (missing `case_id` or `output_contract` field, fabricated `source_quote`, out-of-bounds page number, altered metric/citation number, `unable_to_determine` not marked `pending_review`, missing facet coverage, or generic recommendation) before finishing.

For detailed rubrics and citation-support matrices, see [citation-verification-playbook.md](references/citation-verification-playbook.md).
