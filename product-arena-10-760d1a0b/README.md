# Literature Knowledge Graph Builder (`product-arena-10-760d1a0b`, Reading 15 — V2)

面向 **阅读15｜文献知识图谱构建** 的多篇科研文献实体/别名归一、有向关系抽取、跨篇防混淆审计与多跳 Cypher/JSON 图谱查询 Skill。输出 **`/app/output/result.json`** 及可查询图谱产物 `/app/output/knowledge_graph.{json,cypher}`，并采用防死锁校验消除重试卡死。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步文献图谱协议、元数据隔离、JATS 段落定位、多跳查询与防死锁红线 |
| `README.md` | 无依赖 | 文件清单、CLI 命令、输出契约与异常处置表 |
| `references/kg-schema.json` | 无依赖 | `/app/output/result.json` 输出结构 Schema |
| `references/relation-and-alignment-rules.md` | 无依赖 | 关系词表、多跳查询语法、跨篇对齐/不合并判据 |
| `scripts/inspect_corpus.py` | Python 3.9+（可选 `PyMuPDF`/`pdftotext`） | 自动发现输入目录（可无 `case.json`），隔离各篇元数据与来源格式去重，输出 `corpus_index.{json,md}` |
| `scripts/build_and_query_kg.py` | Python 3.9+ stdlib | 单次调用完成实体/别名归一、有向关系抽取、不合并冲突检测与多跳 Cypher/JSON 查询，输出 `result.json` 与 `knowledge_graph.{json,cypher}` |
| `scripts/validate_kg_output.py` | Python 3.9+ stdlib | 防死锁校验器：仅在缺失/非法 JSON、空交付、错误 `case_id`、占位符时 `exit 1`，其余一致性检查输出 `warnings` 并 `exit 0` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 合成双篇语料端到端图谱与多跳查询示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json` |
| `tests/test_kg_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试（多跳查询、Cypher 导出、别名合并/同名冲突、无 `case.json` 自动发现与防死锁负例）与 Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速开始（Quick Start）

```bash
# 1. 自动发现语料并建立各篇独立段落索引
python3 -B /skills/weekly-skill/scripts/inspect_corpus.py

# 2. 构建知识图谱、执行多跳查询并输出 /app/output/result.json 与 knowledge_graph.{json,cypher}
python3 -B /skills/weekly-skill/scripts/build_and_query_kg.py

# 3. 运行防死锁最终校验
python3 -B /skills/weekly-skill/scripts/validate_kg_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
