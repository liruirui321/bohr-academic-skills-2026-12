# Literature Screening & Smart Ranker (`challenge-2dd1f64c` v2.0.0)

本 Skill 面向 **科研检索｜文献筛选与智能排序（`challenge-2dd1f64c`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库，支持 `fitz` / `pdftotext` PDF 抽取）的全量候选集多格式纳排、预印本/重复导出聚类、防标题党检测（`title_only_bait_risk`）、研究设计分类（`study_design`）、分歧与缺失摘要升级复核、逐条判据矩阵（Per-Criterion Justification Matrix）以及非死锁输出校验流程。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 中英双语 4 步核心工作流（针对标题党、综述混杂、预印本占坑、黑箱排序、冲突掩盖） |
| `README.md` | 无依赖 | 资源清单、自动探测 CLI、输入输出契约与异常恢复表 |
| `references/screening-rubric.md` | 无依赖 | 分层标签、防标题党权重、研究设计分类、预印本优先与确定性平局规则 |
| `references/label-taxonomy.json` | 无依赖 | 机器可读纳排标签体系（相关性分层、证据角色、研究设计、排除原因码） |
| `references/config-schema.json` | 无依赖 | 筛选排序器配置 Schema（权重、阈值、top-k） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` V2 全量筛选矩阵、逐条判据与证据 Schema |
| `scripts/screen_and_rank_papers.py` | Python 3.9+ stdlib（可选 `fitz`/`pdftotext`） | 自动探测输入输出，支持 `.json`/`.jsonl`/`.bib`/`.ris`/`.xml`/`.csv`/`.tsv`/`.txt`/`.md`/`.pdf`，`< 2s` 完成全量分析与排序 |
| `scripts/validate_screening_output.py` | Python 3.9+ stdlib | 非死锁校验：`critical_errors`（exit 1）仅阻断缺失/空交付、`case_id` 不匹配与占位符；其余降级为建议级 `warnings[]`（exit 0） |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例（Synthetic Only） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_screening_skill.py` | Python 3.9+ stdlib | Harbor 规范 + 多格式正例 + 缺失 `case.json` + 阻断错误（exit 1）+ 建议警告（exit 0）测试 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤（支持路径自动探测）

```bash
# 1. 全量扫描候选文献（自动探测 /input、/app/input、./input；可选 --emit-result 直接输出初稿）
python3 -B /skills/weekly-skill/scripts/screen_and_rank_papers.py \
  --out /app/work/screening_analysis.json \
  --md-out /app/work/screening_report.md

# 2. 基于 screening_analysis.json 核验逐条摘要证据与动态 output_contract，写入 /app/output/result.json

# 3. 运行非死锁输出校验（仅 critical_errors 时 exit 1，建议级 diagnostics 写入 warnings[] 并 exit 0）
python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --out /app/work/validation_report.json
```

所有 CLI 参数（`--input-dir`、`--case-json`、`--out-dir`、`--out`、`--analysis-json`）均为可选；当 `case.json` 缺失或输入文件名变化时脚本均能平稳降级运行，不抛出 traceback。

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 重复导出或预印本/正式版并存 | `doi`/`pmid`/`arxiv_id` 或标题-作者-年份重合 | 聚入 `duplicate_clusters`（标注 `preprint_published_pair` 或 `duplicate_export`），优先以正式期刊版为主记录，不重复占排位 |
| 标注意见冲突（同篇同时含纳入/排除意见） | `opinions` 列表存在对立标签 | 强制升级为 `maybe`（`escalate_human_review: true`）并写入 `conflicting_opinions` 与 `uncertainties` |
| 标题党词面误导 | `title_only_bait_risk` 为 `high`/`medium` | 结合 `study_design` 与 `method_evidence_score` 封顶压低综合分，防止无关综述或空洞标题置顶 |
| 摘要或年份缺失 | `abstract` 为空或 `year` 缺失 | 降至 `uncertain_insufficient_info` / `maybe`，标注 `confidence: "low"`，严禁脑补摘要 |
| `case.json` 缺失或空候选集 | 未找到 `case.json` 或记录数为 0 | 从 `task.md`（过滤中英文停用词）提取关键词并正常运行；空候选集标为 `cannot_determine` |
| 有限快照边界声明 | 本地固定候选集（非全网实时库） | 明确声明 `snapshot_scope: "finite_snapshot_only"`，不声称全网查全或伪造人工复核结论 |
