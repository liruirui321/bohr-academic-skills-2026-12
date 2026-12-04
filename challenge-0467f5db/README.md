# Search Coverage & Omission Analyzer (`challenge-0467f5db`)

本 Skill 面向 **科研检索｜检索覆盖率与遗漏分析（`challenge-0467f5db`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的参考集冻结、跨库命中对齐、漏检逐条归因、补检边际收益评估与闭环复核校验流程，重点杜绝四类典型失效：**以结果定义分母、把没找到当作不相关、归因泛泛、补检空转**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步检索覆盖率与遗漏分析协议及防空转/防编造红线 |
| `README.md` | 无依赖 | 资源清单、CLI 快速调用、输入输出契约与异常恢复表 |
| `references/coverage-omission-playbook.md` | 无依赖 | 参考集冻结、多级匹配规则、7 类漏检归因细则、补检停止条件 |
| `references/miss-taxonomy.json` | 无依赖 | 机器可读漏检分类表（原因码、判定证据字段、定向补检策略） |
| `references/config-schema.json` | 无依赖 | 分析器配置 Schema（模糊匹配阈值、时间窗容差、本地增量状态隔离） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化覆盖矩阵与证据溯源 Schema |
| `scripts/analyze_coverage.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 本地文献、Crossref/EuropePMC/出版商响应与增量状态，冻结参考集并计算覆盖/遗漏与边际增量 |
| `scripts/validate_coverage_output.py` | Python 3.9+ stdlib | 10 项确定性校验：分母守恒、逐条漏检归因、补检空转拦截、逐字证据回溯、本地边界诚实声明 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_coverage_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入边界、冻结参考集、对齐各轮检索与本地增量导入状态
python3 -B /skills/weekly-skill/scripts/analyze_coverage.py \
  --input-dir /input \
  --out /app/work/coverage_analysis.json \
  --md-out /app/work/coverage_report.md

# 2. 基于 coverage_analysis.json 完成逐条漏检归因与定向补检分析，输出 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_coverage_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/coverage_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 参考集含重复或撤稿文献 | `doi`/`pmid` 重复或 `status=retracted` | 去重至 `eligible_reference_count` 并保留 `raw_reference_count`；撤稿/不可用单列标注，不直接删行 |
| 标识符冲突（DOI 与标题年份不符） | 同 ID 对应不同规范化标题/年份 | 标为 `identifier_anomaly_or_conflict` 并写入 `uncertainties`，提示人工核对原始文献 |
| 补检空转（新轮次无新增唯一命中） | `new_unique_hits == 0` | 标记 `is_empty_spin: true`，禁止报告遗漏率下降；需切换检索字段、同义表达或数据源 |
| 本地增量导入与真实检索混淆 | 输入存在 `incremental_import_state` | 将 `import_gain` 与 `query_gain` 分开统计，避免把平台数据导入误记为查询式改进 |
| 离线/有限本地源无法覆盖全网最新文献 | 无实时远程 API 响应或 `offline_corpus` | 如实记录 `live_remote_coverage: "not_checked_offline"`，严禁编造实时引用或未见全文结论 |
