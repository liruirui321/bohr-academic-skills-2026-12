---
name: paper-logic-argument-auditor
version: 1.0.0
description: >-
  Source-bound paper logic, claim-evidence alignment, inference chain, and
  cross-section coherence review skill (challenge-16d4414d). Segments full
  manuscripts to sentence-level locators without silent truncation; separates
  author claims from attributed viewpoints, controls, and hypotheticals;
  detects correlation-to-causation leaps and cross-section contradictions; and
  audits outputs for sentence-level actionable revisions and honest coverage.
---

# Paper Logic & Argumentation Review Protocol (`challenge-16d4414d`)

Follow this 4-step workflow for every case (`/input/case.json`, `/input/task.md`, and raw materials such as `.pdf`, `.docx`, `.txt`, `.md`, `.tex`, `.json`). Deliver an itemized, sentence-grounded logic & argumentation audit in `/app/output/result.json`. Never fabricate missing pages, never summarize instead of auditing, and never misclassify attributed viewpoints or intentional controls as author self-contradictions.

---

## Step 1 — Full-Text Sentence Indexing & Attribution Pre-Flight

Run the zero-dependency inspector into `/app/work/inspection.json` and `/app/work/source_index.json`:
```bash
python3 -B /skills/weekly-skill/scripts/inspect_logic_argument_case.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json
```
Review `inspection.json` before evaluating claims:
- Check `coverage_inventory`: total characters, sections detected (`Abstract`, `Introduction`, `Methods`, `Results`, `Discussion`, `Conclusion`), and `has_incomplete_extraction` (`scanned_pages` or unreadable files). Never claim complete full-text review if any section/page is missing or unreadable.
- Inspect automated structural signals:
  - `intro_promises`: research questions, hypotheses, and promised analyses in Abstract/Introduction.
  - `causal_vs_design_cues`: observational/correlational design markers vs strong causal verbs (`causes`, `proves`, `drives`, `导致`, `证明了`).
  - `attribution_and_control_guards`: sentences explicitly marked as third-party viewpoints (`et al.`, `according to`, `前人认为`), negative/baseline controls (`control group`, `对照组`), or hypotheticals (`assuming`, `if ... were`, `假设`). **Never flag these as author self-contradictions.**
  - `direction_cues_by_section`: increase/decrease/significance polarity across Abstract, Results, Tables, and Discussion.

---

## Step 2 — Five Logic Dimensions & Six General Facets

Evaluate **all 5 logic/argumentation dimensions** AND **all 6 general review facets** (`factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`):

1. **`claim_extraction` (`argument_chain`)**: Extract core author claims and their qualifiers from Abstract, Intro, Results, and Discussion. Tag `claim_attribution` (`author_claim` | `attributed_viewpoint` | `hypothetical_or_control` | `cross_section_comparison`).
2. **`evidence_support` (`citation_support` / `factual_verification`)**: Check whether each `author_claim` is backed by this study's data or provided cited literature at matching strength (`conclusion exceeds data`, `citation does not support claim`). If external citation text is missing, mark `pending_review` (`待复核`).
3. **`inference_chain` (`argument_chain` / `method_design`)**: Detect premise-to-conclusion leaps, unstated assumptions, unexcluded confounders/alternative explanations, and **correlation-to-causation conflation** (e.g., cross-sectional survey framed as causal mechanism).
4. **`section_coherence` (`factual_verification` / `statistical_reporting`)**: Audit cross-section links:
   - Intro promised questions/hypotheses vs Methods & Results delivery;
   - Methods variable/metric definitions vs Results reported quantities;
   - Table/Figure numerical direction vs Results/Discussion narrative;
   - Abstract takeaways vs Discussion caveats/limitations.
5. **`severity_and_revision` (`academic_norms` + all facets)**: Calibrate severity explicitly (`affects_main_conclusion`, `correctability`, `affects_reproducibility`) and provide sentence-level edits (which sentence, what evidence to add or how to hedge claim strength).

---

## Step 3 — Strict Grounding, Attribution Hygiene & Actionable Revisions

Every item in `result.findings` MUST satisfy:
- **Sentence-Level Locator**: `location` MUST contain `file`, `section`, `page` (if `.pdf`), `paragraph`, `sentence` (index or tag), and `locator_string` (e.g., `paper.pdf#P5:Sec:Discussion:Para2:Sent3`), NEVER section-only.
- **Verbatim Quote**: `source_quote` copied verbatim from `/app/work/source_index.json`.
- **Attribution Guard**: `claim_attribution` must be set accurately; do NOT mislabel `attributed_viewpoint` or `hypothetical_or_control` as an author defect unless the author adopts/contradicts it without qualification.
- **Category & Severity Discipline**:
  - `category` in `{factual_error, insufficient_evidence, compliance_issue, advisory, passed}`;
  - `severity` in `{critical, major, minor, info}` with non-empty `severity_rationale` (never assign `critical` to `advisory`, and never flatten heterogeneous defects to a single default severity without justification).
- **Executable Recommendation**: specify exact sentence/claim to edit, exact hedge or missing control/evidence to insert (reject vague stubs like `"建议补充论证"` or `"建议加强逻辑"`).

Write `/app/output/result.json` with `case_id`, `result`, `evidence`, `status`, `uncertainties`, `changes`, and all `output_contract` fields.

---

## Step 4 — Deterministic Logic, Attribution & Contract Audit

Run the auditor until exit code `0`:
```bash
python3 -B /skills/weekly-skill/scripts/audit_logic_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```
Resolve any non-zero failure (`SECTION_ONLY_LOCATOR`, `QUOTE_NOT_FOUND_IN_SOURCE`, `ATTRIBUTED_OR_CONTROL_MISREAD`, `VAGUE_OR_EMPTY_RECOMMENDATION`, `MISSING_LOGIC_DIMENSIONS`, `DISHONEST_STATUS_ON_INCOMPLETE_INPUT`) before finishing.

For detailed logic review rubrics and misreading guards, see [logic-argument-playbook.md](references/logic-argument-playbook.md).
