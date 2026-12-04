---
name: literature-screening-smart-ranker
version: 2.0.0
description: >-
  Bilingual (CN/EN) source-bound all-record literature screening, duplicate & preprint-published
  clustering, title-only bait detection, study-design classification, conflict escalation, and
  explainable priority ranking skill (challenge-2dd1f64c). Evaluates candidates against research
  criteria (object, method, design, time window), generates a Per-Criterion Justification Matrix
  with verbatim abstract quotes, and outputs /app/output/result.json plus dynamic output_contract
  deliverables without fabricating global recall, missing abstracts, or human review.
---

# 文献筛选与智能排序｜Literature Screening & Smart Ranker (`challenge-2dd1f64c` v2.0)

本 Skill 面向科研检索后的**全量候选文献相关性判断、去重聚类、分歧升级、可解释排序与证据交付**。
Runtime contract: read actual inputs (`/input/case.json`, `/input/task.md`, and all supplied candidate files/PDFs), work under `/app/work`, deliver `/app/output/result.json` plus any dynamic `output_contract` paths declared in `case.json`, and strictly declare `snapshot_scope: "finite_snapshot_only"`.

---

## 1. 针对的核心失效模式｜Target Failure Modes (`task.md`)

| 失效模式 (Failure Mode) | V2 确定性防线 (Deterministic Guard) | 交付字段 (Output Field) |
| --- | --- | --- |
| **标题党词面误导** (Title-Keyword Bait) | 独立评估摘要/正文方法分（`0.55` 权重）与标题命中分（`0.25`），对仅标题命中或综述降权封顶 | `title_only_bait_risk`, `method_evidence_score` |
| **综述与原始研究混杂** (Mixed Designs) | 自动分类 `original_empirical` / `review_or_meta` / `benchmark_or_dataset` / `synthetic_fixture` | `study_design`, `evidence_role` |
| **重复导出与预印本占坑** (Duplicate/Preprint) | 按 `doi`/`pmid`/`pmcid`/`arxiv_id` 及 `(norm_title, author, year)` 聚类，优先保留正式期刊版 | `duplicate_clusters`, `publication_stage` |
| **黑箱排序无法复核** (Opaque Ranking) | 生成**逐条判据矩阵**，附命中的/未满足的条件、摘要逐字引文与确定性平局键 | `matched_criteria`, `failed_criteria`, `abstract_evidence_quote`, `tie_break_key` |
| **静默漏检与冲突掩盖** (Silent Omission) | 100% 原始记录入账守恒；对立标注意见或缺失摘要强制升级 `maybe` 供人工复核 | `all_record_audit`, `conflicting_opinions`, `escalate_human_review` |

---

## 2. 4 步执行流程｜4-Step Execution Workflow

### Step 1 — 全量盘点与多格式确定性初筛｜Inventory & Deterministic Screening (`< 2s`)

Run the zero-dependency analyzer (auto-discovers `/input`, `/app/input`, `./input`, or cwd; parses `.json`, `.jsonl`, `.bib`, `.ris`, `.xml`, `.csv`, `.tsv`, `.txt`, `.md`, and `.pdf` via `fitz`/`pdftotext` fallback):

```bash
python3 -B /skills/weekly-skill/scripts/screen_and_rank_papers.py \
  --out /app/work/screening_analysis.json \
  --md-out /app/work/screening_report.md
```

- **核查要点**：确认 `case_id`、`output_contract`、`extracted_criteria`（已过滤中英文停用词）以及 `screening_summary.raw_candidate_count` 覆盖全部输入记录。
- **空输入与缺失容错**：若缺失 `case.json` 则从 `task.md` 提取核心术语继续运行；若候选集为空则诚实记录 `status: "cannot_determine"` 与 `uncertainties[]`，严禁补造任何文献。

### Step 2 — 核验研究设计、预印本版本与防标题党证据｜Verify Design, Preprints & Bait Risk

结合 `/app/work/screening_analysis.json` 与原始输入（特别是 PDF 文本或复杂摘要），对照 [screening-rubric.md](references/screening-rubric.md) 与 [label-taxonomy.json](references/label-taxonomy.json) 复核每篇唯一文献：

1. **研究设计与约束**：核对 `study_design`（`original_empirical` / `review_or_meta` / `benchmark_or_dataset` / `synthetic_fixture`）以及发表年份是否符合时间窗口和排除类型。
2. **版本聚类**：核对 `duplicate_clusters` 中的 `preprint_published_pair`（如 `arXiv`/`bioRxiv`/`medRxiv` 与期刊 DOI 配对）与 `duplicate_export`，确保正式期刊版作为主记录且 `member_record_ids` 保留全部原始 ID。
3. **防标题党复核**：当 `title_only_bait_risk` 为 `high` 或 `medium` 时，核对摘要/PDF 正文是否真正验证了目标研究对象与核心方法；切勿仅凭标题词面判 `include`。
4. **分歧与缺失升级**：对 `opinions` 含对立标签（如 `include` 与 `exclude` 并存）或标题命中但缺失摘要的条目，强制设 `screening_decision: "maybe"`、`escalate_human_review: true`、`confidence: "low"`，写入 `conflicting_opinions[]` 与 `uncertainties[]`。

### Step 3 — 组装可复核结果与动态契约交付｜Assemble `result.json` & `output_contract`

将最终结构化结果写入 `/app/output/result.json`（可直接加 `--emit-result` 生成初稿后按实际文本精修），并**动态生成 `case.json` 中 `output_contract` 声明的所有必需文件与字段**：

- **顶层必需字段**：
  - `case_id`：与 `case.json` 严格一致。
  - `status`：`success` | `partial` | `cannot_determine` | `failed`（存在意见分歧、缺失摘要或合成夹具时诚实标为 `partial`）。
  - `status_reason`：简明说明已处理的原始条目数、去重后唯一篇数、升级复核数与有限快照边界。
  - `result`、`evidence[]`、`uncertainties[]`。
- **`result` 核心字段**：
  - `screening_summary`：`raw_candidate_count`、`unique_paper_count`、`duplicate_merged_count`、`include_count`、`maybe_count`、`exclude_count`（满足 `unique + merged == raw` 与 `include + maybe + exclude == unique`）。
  - `ranked_unique_papers[]`：按 `tie_break_key`（决策权重 -> 综合分 -> 方法分 -> 年份降序 -> 规范键升序）连续编号 `1..N`。每条必须含 `relevance_tier`、`screening_decision`、`evidence_role`、`study_design`、`publication_stage`、`title_only_bait_risk`、`matched_criteria`、`failed_criteria`、`abstract_evidence_quote`、`tie_break_key`、`rationale`、`evidence_excerpt`。
  - `duplicate_clusters[]`、`conflicting_opinions[]`、`all_record_audit[]`。
  - `boundary_disclosure`: `{"snapshot_scope": "finite_snapshot_only", "global_recall_claimed": false, "human_review_fabricated": false}`。
- **`evidence[]`**：包含核心纳入/排除条目的 `element_id`、`source_document_id`、`locator`、`verbatim_excerpt`（必须逐字出自本地输入文本）。
- **动态 `output_contract`**：若 `case.json` 的 `output_contract` 要求额外路径（如 Markdown 报告或 CSV 清单），同步写入 `/app/output/` 对应路径并确保非空。

### Step 4 — 非死锁一致性校验｜Non-Deadlocking Validation

交付前运行确定性校验脚本（自动探测 `/input`、`/app/output` 与 `case.json`）：

```bash
python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --out /app/work/validation_report.json
```

- **阻断级错误（`critical_errors`，exit `1`）**：仅在以下 4 种情况触发：
  1. `/app/output/result.json` 缺失或非法 JSON；
  2. 空交付（`result` 为空/缺失，或 `output_contract` 声明的必需文件缺失/为空）；
  3. `case.json` 提供了 `case_id` 但 `result.json` 缺失或不匹配；
  4. 输出中残留未替换占位符（`TODO` / `TBD` / `FIXME` / `lorem ipsum` / `placeholder` / `[insert...`）。
  发现 `critical_errors` 时修复对应问题并重跑一次即可。
- **建议级诊断（`warnings[]`，exit `0`）**：记录守恒偏差、缺字段、逐字摘录未精确匹配等提示；按需微调即可，**严禁陷入无限脚本重试循环**。

---

## 3. 异常处理与红线｜Guardrails

- **严禁编造数据**：不得脑补缺失摘要、年份、DOI、全网查全率（`global recall`）或虚假人工终审定论（`human panel consensus`）。
- **合成夹具透明标识**：输入中明确标注的合成重复导出或分歧意见夹具（如 `synthetic_fixture`）须按输入夹具忠实记录与升级，不伪装成真实专家共识。
- **详细参考**：评分权重公式、分层标签定义与 JSON Schema 见 [screening-rubric.md](references/screening-rubric.md)、[label-taxonomy.json](references/label-taxonomy.json) 与 [output-schema.json](references/output-schema.json)。

---

## 4. 评分与分层速查｜Scoring & Decision Quick Reference

- **综合得分公式**：`composite_score = 0.55 * method_evidence_score + 0.25 * title_match_score + 0.20 * constraint_compliance`
- **纳入 (`include` / `core_evidence`)**：无分歧与排除项，且 `composite_score >= 0.65` 且 `method_evidence_score >= 0.50`。
- **待定 (`maybe`)**：输入意见冲突（强制 `escalate_human_review: true`）、标题命中但摘要缺失（`uncertain_insufficient_info`）、或 `0.35 <= composite_score < 0.65`。
- **排除 (`exclude` / `out_of_scope`)**：命中 `exclude_study_types`、超出年份窗口、`title_only_bait_risk: "high"` 封顶（`<= 0.34`）或相关性过低（`< 0.35`）。
