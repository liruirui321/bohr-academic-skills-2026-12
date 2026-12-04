# Literature Knowledge Graph Builder (`product-arena-10-760d1a0b`, Reading 15)

本 Skill 面向 **阅读15｜文献知识图谱构建（`product-arena-10-760d1a0b`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多篇科研文献图谱抽取、跨篇实体对齐与防混淆审计、可控关系查询与逐段证据校验流水线。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步文献知识图谱构建与防跨篇混用规范 |
| `README.md` | 无依赖 | 文件清单、CLI 命令、输入输出契约与异常处置表 |
| `references/kg-schema.json` | 无依赖 | `/app/output/result.json` 输出结构 JSON Schema |
| `references/relation-and-alignment-rules.md` | 无依赖 | 关系受控词表、直接证据 vs 综述转述区分、跨篇合并/不合并判据与 JATS 定位规则 |
| `scripts/inspect_corpus.py` | Python 3.9+ stdlib（可选探测 `pdftotext`） | 盘点 `corpus-manifest.json` / `material.json` / `primary-material.json` / `secondary-material.json` / `secondary-publisher.xml` 或 PDF/TXT，严格隔离各篇元数据并建立段落索引 |
| `scripts/build_and_query_kg.py` | Python 3.9+ stdlib | 基于稿件或确定性候选抽取构建图谱，执行别名对齐与不合并冲突审计，并运行 >=3 条图谱查询输出 `/app/output/result.json` |
| `scripts/validate_kg_output.py` | Python 3.9+ stdlib | 12 项确定性输出校验：契约字段、独立 `source_id`/`paragraph_id`、禁编造 PDF 页码、逐字回溯、>=3 条查询与防混淆记录 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成双篇语料端到端示例说明 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（非正式案例结果） |
| `tests/test_kg_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试与负例回归测试 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入语料并建立各篇独立段落索引
python3 -B /skills/weekly-skill/scripts/inspect_corpus.py \
  --input-dir /input \
  --out /app/work/corpus_index.json \
  --md-out /app/work/corpus_index.md

# 2. 构建图谱并执行至少 3 条可复核查询（可传入 Agent 精修的 --draft /app/work/kg_draft.json）
python3 -B /skills/weekly-skill/scripts/build_and_query_kg.py \
  --case-json /input/case.json \
  --corpus-json /app/work/corpus_index.json \
  --out-dir /app/output

# 3. 12 项确定性验收校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_kg_output.py \
  --case-json /input/case.json \
  --corpus-json /app/work/corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 同篇多格式误判为多篇 | 如 `secondary-material.json` 与 `secondary-publisher.xml` 同属一篇 DOI/来源 | 按 `corpus-manifest.json` 归入同一 `source_id`，不计为跨篇证据 |
| 根元数据跨篇污染 | 根 `DOI`/`title`/`authors` 仅属于 Paper 1 | 严格按 `manifest` 或文件各自头信息绑定，禁止套用到 Paper 2 |
| 无 PDF 页码语料 | `has_pdf_pages: false`（如 JATS XML/JSON 段落流） | 仅使用 `paragraph_id`/`section`/`locator`，严禁把自建页码 `1` 标为原 PDF 页 |
| 跨篇同名概念/样品冲突 | 两篇出现相同通用术语但样品/模型/条件不同 | 记入 `non_merge_conflicts[]` 并保留各自篇内实例节点，禁止合并数值结论 |
| 缺失图像/附件/底层数据 | 仅提供正文段落及线性化公式 | 在 `uncertainties[]` 明确列出不可核验边界，不推算缺失数值 |
| 查询无结果或证据不足 | 查询目标在图中无支撑边或仅有推测语句 | 在查询结果 `unconfirmed_or_missing` 如实声明无法确认 |
