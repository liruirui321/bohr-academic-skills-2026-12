# Structured Literature Notes & Paper Card Builder (`product-arena-06-6d8cf72b`, Reading 10)

本 Skill 面向 **阅读10｜文献总结与结构化笔记（`product-arena-06-6d8cf72b`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的论文结构解析、章节对齐摘要、可比论文卡片、可检索知识点归并及逐段/逐页锚点校验流程。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步文献结构化笔记标准流程与防失真/防脱离原文规则 |
| `README.md` | 无依赖 | 文件清单、CLI 命令、输出字段说明与异常处理表 |
| `references/notes-schema.json` | 无依赖 | `/app/output/result.json` 结构化笔记输出 Schema |
| `references/section-alignment-guide.md` | 无依赖 | 章节骨架对齐、前提条件保留、术语消歧与机审/人审划分指南 |
| `scripts/inspect_paper_structure.py` | Python 3.9+ stdlib（自动探测 `pdftotext`/`pdfinfo`） | 提取论文章节层级、阅读序文本块、图表公式锚点与缩写候选，标记扫描/加密/乱码异常 |
| `scripts/build_structured_notes.py` | Python 3.9+ stdlib | 生成章节对齐摘要、`paper_card`、去重 `knowledge_items[]`、`terminology_map[]` 与 Markdown 可复用笔记 |
| `scripts/validate_notes_output.py` | Python 3.9+ stdlib | 10 项确定性验收校验：契约字段、章节顺序对齐、前提条件覆盖、逐字回溯、页码/段落真实性与防占位符检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成论文笔记端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作接口说明，非正式案例结果） |
| `tests/test_notes_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试与负例回归测试 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 解析论文结构、章节骨架与段落/页码锚点
python3 -B /skills/weekly-skill/scripts/inspect_paper_structure.py \
  --input-dir /input \
  --out /app/work/parsed_paper.json \
  --md-out /app/work/parsed_paper.md

# 2. 构建结构化笔记与论文卡片（可传入 Agent 精修的 --draft /app/work/notes_draft.json）
python3 -B /skills/weekly-skill/scripts/build_structured_notes.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output

# 3. 运行 10 项确定性校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_notes_output.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 加密 / 权限锁定 PDF | `pdfinfo` 返回 `Encrypted: yes` 或加密标记 | 标记 `status: "unreadable"`，记入 `uncertainties[]`，提示人工提供可读取副本 |
| 无文字层扫描页 | 单页提取字符 `< 40` (`needs_ocr_pages`) | 如实记录页码并降级为 `"partial"`/`"unreadable"`，严禁脑补未读正文 |
| 双栏错序 / 跨页断行 | `pdftotext -bbox-layout` 宽度与 X 轴沟槽探测 | 分栏按 `(column_index, yMin)` 排序并校验连续性 |
| 缺失图表 / 公式细节 | 原文仅含图题或线性化文本 | 在 `not_reported` 与 `uncertainties[]` 标出，并将依赖图表的条目设为 `human_review_required` |
| 非中文论文 / 长篇幅 | 外文术语缩写多、章节多 | 保留原文术语与缩写映射表 `terminology_map[]`，按原始章节编号分段锚定 |
