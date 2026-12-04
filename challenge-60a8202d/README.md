# Citation Tracing & Related-Work Discovery / 引文追踪与关联文献发现 (`challenge-60a8202d`, V2)

本 Skill 面向 **科研检索｜引文追踪与关联文献发现（`challenge-60a8202d`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的双向引文图构建、桥接论文排序、预印本/会议/期刊版本身份归并、多跳路径解释、共被引/文献耦合发现与非死锁诊断校验工具链。

---

## 1. 交付文件清单（V2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 双语（CN+EN）4 步引文追踪与桥接发现工作流 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |
| `references/citation-tracing-playbook.md` | 无依赖 | 前向/后向语义、身份合并规则、停止判据与路径解释规范 |
| `references/edge-taxonomy.json` | 无依赖 | 机器可读引文边类型与网络角色枚举表 |
| `references/config-schema.json` | 无依赖 | 引文追踪引擎配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 引文网络与路径 Schema |
| `scripts/trace_citations.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 自动发现输入；双向引文 BFS、版本归并（防同名误并）、桥接论文评分排序与停止判据 |
| `scripts/build_citation_output.py` | Python 3.9+ stdlib | 自动组装 `/app/output/result.json` 与报告，动态适配 `case.json` 的全部 `output_contract` 字段 |
| `scripts/validate_citation_output.py` | Python 3.9+ stdlib | 非死锁诊断校验：仅对关键阻断项返回 `exit 1`，其余作为结构化 `warnings` 报告 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json` |
| `tests/test_citation_skill.py` | Python 3.9+ stdlib | Harbor 合规、自动发现/缺 `case.json`、双向图与桥接排序、动态契约及 13 项单测 |

---

## 2. 快速调用步骤（支持自动路径发现）

```bash
# 1. 构建双向引文图、合并版本节点并排序桥接论文（< 1s）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/trace_citations.py \
  --out /app/work/citation_trace.json --md-out /app/work/citation_report.md

# 2. 组装 /app/output/result.json 与报告（动态适配 output_contract）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_citation_output.py \
  --out-dir /app/output

# 3. 运行非死锁诊断校验（critical_errors 为空即 exit 0）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --out-dir /app/output --out /app/work/validation_report.json
```
