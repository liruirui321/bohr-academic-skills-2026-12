# Literature & Material Auto-Classifier / 文献与资料自动分类 (`challenge-666fefb0`, V2)

本 Skill 面向 **科研资料管理｜文献与资料自动分类（`challenge-666fefb0`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的受控词表加权置信度评分与多标签平局裁决、受控标签归一、降级安全自动命名、SHA-256 哈希与版本区分、幂等可回滚整理及非死锁诊断校验工具链。

---

## 1. 交付文件清单（V2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 双语（CN+EN）4 步批量分类与可回滚整理工作流 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |
| `references/classification-playbook.md` | 无依赖 | 目录层级规范、跨主题归属、受控标签同义合并与命名降级规则 |
| `references/controlled-tag-vocab.json` | 无依赖 | 机器可读受控标签词表、同义词映射与版本优先级表 |
| `references/config-schema.json` | 无依赖 | 分类整理引擎配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 分类清单、操作日志与回滚计划 Schema |
| `scripts/classify_and_organize.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 自动发现输入；加权分类置信度与平局裁决、SHA-256 去重、版本分组、安全命名与幂等物化 |
| `scripts/build_classification_output.py` | Python 3.9+ stdlib | 自动组装 `/app/output/result.json` 与报告，动态适配 `case.json` 的全部 `output_contract` 字段 |
| `scripts/validate_classification_output.py` | Python 3.9+ stdlib | 非死锁诊断校验：仅对关键阻断项返回 `exit 1`，其余作为结构化 `warnings` 报告 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json` |
| `tests/test_classification_skill.py` | Python 3.9+ stdlib | Harbor 合规、自动发现/缺 `case.json`、置信度与平局裁决、动态契约及 12 项单测 |

---

## 2. 快速调用步骤（支持自动路径发现）

```bash
# 1. 盘点输入批次、置信度评分、SHA-256 去重并幂等物化（< 1s）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/classify_and_organize.py \
  --materialize-dir /app/work/classified_library \
  --out /app/work/classification_analysis.json --md-out /app/work/classification_report.md

# 2. 组装 /app/output/result.json 与报告（动态适配 output_contract）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_classification_output.py \
  --out-dir /app/output

# 3. 运行非死锁诊断校验（critical_errors 为空即 exit 0）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_classification_output.py \
  --out-dir /app/output --out /app/work/validation_report.json
```
