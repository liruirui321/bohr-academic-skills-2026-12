# Cross-Language Literature Search & View Alignment (`challenge-802a7115`)

本 Skill 面向 **科研检索｜跨语言文献检索（`challenge-802a7115`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多语种术语对齐与假朋友词/字面直译陷阱核验、跨脚本跨库去重归并（DOI、译文标题、第一作者+年份+概念）、分语种覆盖度与语言偏倚（Language Bias）结论偏移预警、原文字面保留+英文规范化溯源，以及非死锁校验工具链。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步精简协议：多语盘点、假朋友复核、跨脚本去重与偏倚审计、非死锁校验 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤与异常处置说明 |
| `references/crosslingual-playbook.md` | 无依赖 | 跨脚本去重分层、受控术语与回译复核、语言偏倚预警规则 |
| `references/view-taxonomy.json` | 无依赖 | 机器可读视图类型、语种脚本规则与错配风险分类表 |
| `references/config-schema.json` | 无依赖 | 分析器配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 跨语言检索结果与偏倚审计 Schema |
| `scripts/analyze_crosslingual.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点多格式多语种记录，完成跨脚本去重、语言覆盖度与偏倚分析及双语溯源 |
| `scripts/validate_crosslingual_output.py` | Python 3.9+ stdlib | 10 项确定性校验（非死锁：V2 建议进 `warnings[]` exit 0，致命错误 exit 1） |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题双语检索端到端说明 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式示意，非正式案例答案） |
| `tests/test_crosslingual_skill.py` | Python 3.9+ stdlib | 单元测试 + V2 跨脚本/偏倚/假朋友测试 + 10 项负向对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_crosslingual.py \
  --input-dir /input \
  --out /app/work/crosslingual_analysis.json \
  --md-out /app/work/crosslingual_report.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_crosslingual_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/crosslingual_analysis.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```
