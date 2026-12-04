# Literature Screening & Smart Ranker (`challenge-2dd1f64c`)

本 Skill 面向 **科研检索｜文献筛选与智能排序（`challenge-2dd1f64c`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的全量候选集纳排与去重聚类、防标题党词面误导的多维相关性打分、分歧与缺失摘要升级复核、确定性平局处理与逐条原文证据解释、以及 10 项输出一致性校验流程。重点杜绝四类典型失效：**只看标题词面打分导致无关综述置顶、静默漏掉候选集条目、重复导出/预印本占坑、无原文依据的“看起来合理”排序**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步全量文献筛选、冲突裁定与可解释排序协议 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/screening-rubric.md` | 无依赖 | 分层标签定义、防标题党权重公式、冲突升级规则与确定性平局处理 |
| `references/label-taxonomy.json` | 无依赖 | 机器可读纳排标签体系（相关性分层、证据角色、排除原因码） |
| `references/config-schema.json` | 无依赖 | 筛选排序器配置 Schema（标题/方法权重、模糊去重阈值、k 值切分） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 全量筛选矩阵、排序清单、冲突与证据 Schema |
| `scripts/screen_and_rank_papers.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 全部候选记录、去重合并、分歧检测、多条件打分与可解释排序 |
| `scripts/validate_screening_output.py` | Python 3.9+ stdlib | 10 项确定性校验：全量记录守恒、标签汇总一致、逐条理由完整、冲突强制升级、逐字证据回溯 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_screening_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 全量扫描候选文献、聚类重复导出、检测标注分歧并执行可解释打分排序
python3 -B /skills/weekly-skill/scripts/screen_and_rank_papers.py \
  --input-dir /input \
  --out /app/work/screening_analysis.json \
  --md-out /app/work/screening_report.md

# 2. 基于 screening_analysis.json 核验逐条摘要证据，写入 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/screening_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 候选集含重复导出或预印本/正式版 | `doi`/`pmid`/`arxiv_id` 或标题-作者-年份重合 | 聚入 `duplicate_clusters`，主记录保留，其余标为 `duplicate_merged`，不重复占排位 |
| 标注意见冲突（同篇同时含纳入/排除意见） | `opinions` 列表存在对立标签 | 强制升级为 `maybe`（`escalate_human_review: true`）并写入 `conflicting_opinions` 与 `uncertainties` |
| 摘要或年份缺失导致无法判定约束 | `abstract` 为空或 `year` 缺失 | 降至 `uncertain_insufficient_info` / `maybe`，标注 `confidence: "low"`，严禁脑补摘要 |
| 标题命中关键词但研究设计/对象不符 | `excluded_study_types` 命中或核心方法缺失 | 压低 `method_evidence_score` 并依规则归入 `exclude` 或 `background` |
| 有限快照边界声明 | 本地固定候选集（非全网实时库） | 明确声明 `snapshot_scope: "finite_snapshot_only"`，不声称全网查全或伪造人工复核结论 |
