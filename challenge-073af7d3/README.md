# Research Frontier & Trend Analyzer (`challenge-073af7d3`)

本 Skill 面向 **文献综述｜研究前沿与趋势分析（`challenge-073af7d3`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多源题录去重、出版年份口径归一化（见刊/在线发表/预印本/缺年份隔离）、可复算年度统计与小样本波动警示、主题演化与术语漂移辨析、多口径阶段代表作选取及带排除证据的研究空白核验流程，重点杜绝：**把前几条检索结果当“前沿”、把术语换名当“新兴主题”、仅按总被引排序遗漏首创与新近工作、以及把“没检索到”当成“研究空白”**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步研究前沿与时间趋势分析协议及防误判红线 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/trend-analysis-playbook.md` | 无依赖 | 年份口径归并、小样本拐点判定、术语漂移辨析与空白排除证据细则 |
| `references/trend-gap-taxonomy.json` | 无依赖 | 机器可读演化类型、代表作入选口径、空白类型与不确定性分类表 |
| `references/config-schema.json` | 无依赖 | 趋势分析器配置 Schema（小样本警示阈值、去重开关、年份口径策略） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 年度分布、主题演化、代表作与空白 Schema |
| `scripts/analyze_research_trends.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 去重题录、统计年度分布与占比、识别年份口径差异与小样本年份、输出时间切片统计 |
| `scripts/validate_trend_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：年度计数守恒、阶段代表作口径覆盖、空白排除证据、逐字回溯与防越界检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_trend_skill.py` | Python 3.9+ stdlib | 单元测试 + 9 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 去重题录、归一化年份口径并计算年度数量与占比趋势
python3 -B /skills/weekly-skill/scripts/analyze_research_trends.py \
  --input-dir /input \
  --out /app/work/trend_analysis.json \
  --md-out /app/work/trend_report.md

# 2. 基于统计输出主题演化、各阶段代表作与有排除证据的研究空白至 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_trend_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/trend_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 年份缺失或见刊/预印本口径冲突 | `unknown_year_count > 0` 或多日期字段不一致 | 单列 `unknown_year` 并在 `date_provenance_summary` 说明口径对末尾年份的影响 |
| 单年样本量过小导致增长率虚高 | `record_count < 5` | 标为 `small_sample_fluctuation` 并写入 `uncertainties[]`，禁止宣称“爆发式拐点” |
| 同一概念跨时期换词或同名异义 | 术语变化但方法/对象一致 | 标为 `terminology_drift` 而非 `emerging`，给出词表映射依据 |
| 仅凭总被引筛选代表作 | 新近时期或方法首创被遗漏 | 校验器要求同时具备 `foundational_method` / `recent_frontier_shift` 等多元入选口径 |
| 无支撑文献的空泛“研究空白” | `exclusion_evidence` 为空或未列检索范围 | 校验器拦截，要求给出具体检索边界及反复失败/冲突证据位置 |
