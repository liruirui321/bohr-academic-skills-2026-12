---
name: paper-logic-argument-auditor
version: 2.0.0
description: >-
  Source-bound bilingual (CN+EN) paper logic, claim-evidence alignment,
  inference chain, and cross-section coherence audit skill (challenge-16d4414d).
  Performs full-text sentence indexing with PyMuPDF/pdftotext hyphenation cleanup,
  pre-analyzes unfulfilled promises and cross-section numeric/polarity diffs,
  guards third-party citations, controls, limitations, and counterfactuals against
  false-positive self-contradiction flags, and validates deliverables with a
  non-deadlocking auditor.
---

# 论文逻辑与论证审查协议 | Paper Logic & Argumentation Audit Protocol (`challenge-16d4414d`)

You are conducting a source-bound, sentence-grounded **Paper Logic & Argumentation Review (论文逻辑与论证审查)**. Deliver an itemized audit in `/app/output/result.json` (or `./output/result.json` outside container) plus every path and field required by `case.json`'s `output_contract`.

**Core Red Lines / 核心红线**:
- Never substitute a prose summary ("结构完整、论证充分") for itemized defects.
- Never truncate long papers silently or fabricate unreadable pages.
- Never misclassify cited third-party viewpoints, negative/sham controls, explicit limitations, or counterfactual hypotheticals as author self-contradictions.

---

## Step 1 — 全文无截断索引与预分析 | Full-Text Indexing & Pre-Analysis (`< 2s`)

Run the inspector **once** (auto-discovers `/input`, `/app/input`, `./input`, or cwd; tolerates missing `case.json`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_logic_argument_case.py \
  --out /app/work/inspection.json
```

*(Outside container, pass `--input-dir <dir> --out ./work/inspection.json`.)*

Inspect `/app/work/inspection.json` and `/app/work/source_index.json` before auditing claims:
1. **防截断与诚实覆盖 (`coverage_inventory`)**: Verify `total_sentences`, `sections_detected`, and `has_incomplete_extraction` (`scanned_pages`, missing files). If any page or section is unreadable, **never** report complete full-text review—set `status.code = "partial"` and record exact gaps in `uncertainties` and `result.unchecked_items`.
2. **承诺-交付预检 (`unfulfilled_promises_candidates`)**: Check Abstract/Introduction hypotheses and promised analyses (`H1/H2`, `longitudinal`, `subgroup`, `ablation`, `follow-up`, `纵向`, `亚组`, `消融`, `随访`) flagged as absent in Methods or Results.
3. **跨章节数值与方向预检 (`cross_section_numeric_and_polarity_diffs`)**: Inspect cross-section conflicts in `N`/`n`, `%`, `p`-values, significance polarity, and increase/decrease direction across Abstract, Results, Tables, and Discussion.
4. **归属与对照护栏 (`expanded_attribution_control_guards`)**: Review pre-tagged `third_party_viewpoint` (`et al.`, `(Author, Year)`, `[12]`), `experimental_control` (`negative/sham/placebo control`), `limitation_or_future_work`, and `counterfactual_hypothetical` (`assuming`, `if ... were`, `假定`). Exclude these from author self-contradiction flags unless the authors adopt them as their own unqualified thesis.
5. **因果跳跃线索 (`causal_vs_design_cues`)**: Cross-check observational/cross-sectional designs against causal claims (`causes`, `proves`, `drives`, `导致`, `证明了`).

---

## Step 2 — 五大逻辑维度与六大审查面逐条核查 | 5 Logic Dimensions × 6 General Facets

Audit the full indexed manuscript across **all 5 logic dimensions** and **all 6 general review facets** (`factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`):

1. **`claim_extraction` (`argument_chain`) — 论点与限定条件抽取**:
   Extract core author claims and scope qualifiers (population, timeframe, dosage, in vitro/vivo) across Abstract, Intro, Results, and Discussion. Tag `claim_attribution`: `author_claim` | `attributed_viewpoint` | `hypothetical_or_control` | `cross_section_comparison`.
2. **`evidence_support` (`citation_support` / `factual_verification`) — 主张与证据强度匹配**:
   Check whether each `author_claim` is supported by this study's data or provided references at matching strength (`conclusion exceeds data`, `citation mismatch`). If an external cited paper is absent from `/input`, mark `verification_status: "pending_review"` (`待复核`) instead of guessing.
3. **`inference_chain` (`argument_chain` / `method_design`) — 推理链与因果跳跃审查**:
   Detect premise-to-conclusion leaps, unstated assumptions, unexcluded confounders/alternative explanations, and **correlation-to-causation conflation** (e.g., cross-sectional survey framed as causal mechanism).
4. **`section_coherence` (`factual_verification` / `statistical_reporting`) — 跨章节衔接核对**:
   Verify four cross-section links: (a) Intro promises -> Methods/Results delivery; (b) Methods definitions -> Results metrics; (c) Table/Figure values & directions -> Results/Discussion prose; (d) Abstract takeaways -> Discussion limitations.
5. **`severity_and_revision` (`academic_norms` + all facets) — 严重度校准与可执行改写**:
   Calibrate `severity` (`critical` | `major` | `minor` | `info`) with explicit `severity_rationale`:
   - `critical`: Invalidates a main conclusion, introduces a factual/numeric contradiction, or leaves a core causal claim unsubstantiated.
   - `major`: Unfulfilled Intro promise, missing confounder/alternative explanation, or mismatched scope/statistics that can be fixed via targeted analysis or hedging.
   - `minor`: Secondary wording overreach or localized clarity gap that does not overturn primary findings.
   - `info`: Verified passed check or non-blocking advisory note (never assign `critical` to `advisory`).

---

## Step 3 — 句子级定位、防误读与动态契约交付 | Sentence Grounding & Dynamic Contract Output

Ensure every item in `result.findings` defends against all 7 common Agent failure modes:

| 常见失败模式 / Failure Mode | 强制规范 / Mandatory Guardrail |
| --- | --- |
| 1. 摘要复述代替审查 | Report atomic defects in `result.findings[]` + verified checks in `passed_items[]`. |
| 2. 定位只到章节名 | Populate `location` (`file`, `section`, `page`, `paragraph`, `sentence`, `locator_string` e.g. `paper.pdf#P5:Sec:Discussion:paragraph2:Sent3`). |
| 3. 误判他人观点/对照组/假设 | Set `claim_attribution` accurately; never flag guarded sentences as author self-contradictions. |
| 4. 严重度失真全标“中” | Provide `severity_rationale` tied to conclusion impact, correctability, and reproducibility. |
| 5. 建议空洞不可执行 | State exact sentence to edit and exact hedge or missing control/evidence (reject `"建议补充论证"`). |
| 6. 长文截断漏检跨节矛盾 | Verify `truncation_applied: false`; cite `source_index.json` across all sections. |
| 7. 过程不可复核 | Preserve `/app/work/inspection.json`, `source_index.json`, `audit_report.json`, and `evidence[]`. |

Write `/app/output/result.json` (and every additional file/field in `case.json`'s `output_contract`) with:
- `case_id` (matching `case.json` when provided)
- `result`: `summary`, `findings` (each with `finding_id`, `facet`, `logic_dimension`, `claim_attribution`, `category`, `severity`, `severity_rationale`, `verification_status`, `location`, `source_quote` copied verbatim from `source_index.json`, `claim_or_target`, `judgment_basis`, `recommendation`, `evidence_ids`), `facet_coverage` (all 6 general facets + all 5 logic dimensions), `passed_items`, `pending_review_items`, `unchecked_items`
- `evidence[]` (`evidence_id`, `finding_id`, `source_file`, `locator`, `verbatim_excerpt`, `source_status`)
- `status` (`code`: `success` | `partial` | `unable_to_determine` | `refused` | `failed`, `reason`), `uncertainties[]`, `changes[]`
- Zero unreplaced placeholders (`TODO`, `TBD`, `FIXME`, `lorem ipsum`, `placeholder`, `[insert...]`).

---

## Step 4 — 非阻塞确定性审计 | Non-Deadlocking Post-Audit

Run the validator **once** after writing deliverables (auto-discovers inputs & `/app/output` vs `./output`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_logic_output.py \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```

- **Exit `1` (`critical_errors` non-empty)**: Only triggered by missing/invalid `result.json`, empty `result` or missing/empty required `output_contract` path, `case_id` mismatch, or unreplaced placeholders. Fix immediately and re-run once.
- **Exit `0` with `warnings[]`**: Style, schema, locator, or quote diagnostics are non-blocking advisory warnings; resolve genuine locator or quote warnings in one clean pass without entering retry loops.

### Exception Handling / 异常处理速查
- **Scanned PDF / Unreadable File (`has_incomplete_extraction: true`)**: Do not guess missing pages; set `status.code = "partial"`, list exact `scanned_pages` in `uncertainties[]` and `result.unchecked_items[]`.
- **Missing `case.json` or External Citation**: Auto-discover materials from `--input-dir` / cwd; mark unverified external references as `verification_status: "pending_review"` (`待复核`) in `result.pending_review_items[]`.
- **Dynamic `output_contract`**: When `case.json` declares extra output paths (e.g., Markdown report or JSON summary), write non-empty files for every required path under `/app/output/` before running `audit_logic_output.py`.

For detailed rubrics, misreading exemption rules, and schemas, see [logic-argument-playbook.md](references/logic-argument-playbook.md) and [output-schema.json](references/output-schema.json).
