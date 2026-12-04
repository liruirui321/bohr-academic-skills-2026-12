# Multi-Document Scientific Comparison & Synthesis (`challenge-95061011`)

本 Skill 面向 **多文档比较与整合（`challenge-95061011`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的跨文献共同字段抽取、六维可比性前置门控、防非法池化（Anti-Pooling）审计与可回溯冲突归因流程，聚焦 **对得齐、填得准、说得清、查得回** 四大核心指标。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步多文档比较、六维可比性检验与防非法池化红线 |
| `README.md` | 无依赖 | 交付清单、CLI 调用步骤与异常恢复表 |
| `references/comparison-playbook.md` | 无依赖 | 共同字段词典、六维可比性矩阵（`task/metric/units/material/pollutant/budget`）、冲突归因与 12 点校验口径 |
| `references/config-schema.json` | 无依赖 | 多文档比较配置 Schema（禁止非法池化、强制保留未报告/不可比条件） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 比较矩阵、可比性判定与证据定位输出 Schema |
| `scripts/inspect_corpus_workorder.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 读取 `comparison-workorder.json` 与全部语料，按 `(source_document_id, paragraph_id)` 建索引并抽取六维可比性线索 |
| `scripts/validate_comparison_output.py` | Python 3.9+ stdlib | 12 项确定性防伪与防混并校验：多篇覆盖、逐格溯源、原文反串篇核查、六维可比性、严禁异质数据集/染料池化 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题多文档比较端到端示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 解析 /input/comparison-workorder.json 与全部语料，生成段落级索引
python3 -B /skills/weekly-skill/scripts/inspect_corpus_workorder.py \
  --input-dir /input \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md

# 2. 按同一字段体系填写对比矩阵、六维可比性评估、可比子集综合与冲突归因，写出 /app/output/result.json

# 3. 运行 12 项确定性溯源与防池化校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_comparison_output.py \
  --case-json /input/case.json \
  --corpus-index /app/work/corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 仅摘要单篇或漏掉语料文档 | `validate_comparison_output.py` 校验覆盖篇数 `< 2` 或漏篇 | 阻断验收（exit 1），补全全部语料入表或标明无关/不可读原因 |
| 张冠李戴（单元格值与标注论文不符） | `verbatim_excerpt` 未在标注的 `source_document_id` 中命中 | 报错定位到具体单元格与 `source_document_id`，强制回查原文修正 |
| 非法池化不同数据集 / 染料 / 单位 | `quantitative_synthesis` 合并了在 `task/metric/units/material/pollutant/budget` 上不可比的文献 | 触发 `ILLEGAL_POOLING`（exit 1），拆分为仅同口径可比子集或改作分层定性对比 |
| 原文未报告某实验条件或指标 | 语料缺失对应字段 | 显式记录 `value: "not_reported"` 并汇总至 `unreported_conditions`，严禁跨篇推测补齐 |
| 多版本预印本 / 重复论文 | 索引器检测到重复标题/DOI 或高相似文本 | 在索引与 `uncertainties` 中标注多版本关系，避免当成独立重复样本计入 |
| 主题不相关或 PDF 损坏 | 语料无文字层或偏离 `comparison-workorder.json` 研究对象 | 如实保留在 `excluded_or_unreadable_documents` 与 `uncertainties`，说明排除依据 |
