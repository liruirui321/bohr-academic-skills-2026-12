# Structured Literature Notes & Paper Card Builder (`product-arena-06-6d8cf72b`, V2)

本 Skill 面向 **阅读10｜文献总结与结构化笔记（`product-arena-06-6d8cf72b`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的自动路径发现、多格式论文解析（PDF 双栏阅读序 / DOCX / Markdown / XML / JSON）、章节对齐摘要、前提条件绑定论文卡片、粒度化“论断-证据-局限”知识点、`terminology_map[]` 双语术语表、明确缺失细节标记（`missing_detail_flags[]`）与零死锁校验。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步双语文献结构化笔记标准流程与防失真/防脱离原文规则 |
| `README.md` | 无依赖 | 文件清单、CLI 命令、输出字段说明与异常处理表 |
| `references/notes-schema.json` | 无依赖 | `/app/output/result.json` 结构化笔记输出 Schema |
| `references/section-alignment-guide.md` | 无依赖 | 章节骨架对齐、前提条件保留、术语消歧与机审/人审划分指南 |
| `scripts/inspect_paper_structure.py` | Python 3.9+ stdlib（自动探测 `pdftotext`/`pdfinfo`） | 自动发现输入、双栏 PDF 阅读序重组、章节层级、图表锚点与中英双语术语抽取 |
| `scripts/build_structured_notes.py` | Python 3.9+ stdlib | 生成章节对齐摘要、可比 `paper_card`、粒度化 `knowledge_items[]`、`missing_detail_flags[]` 与动态契约 `result.json` |
| `scripts/validate_notes_output.py` | Python 3.9+ stdlib | 零死锁校验器：仅致命契约/空交付/错 `case_id`/占位符 `exit 1`，其余入 `warnings` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成论文笔记端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作接口说明，非正式案例结果） |
| `tests/test_notes_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试 + 致命/警告双轨负向测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_paper_structure.py \
  --out /app/work/parsed_paper.json \
  --md-out /app/work/parsed_paper.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_structured_notes.py \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_notes_output.py \
  --parsed-json /app/work/parsed_paper.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
