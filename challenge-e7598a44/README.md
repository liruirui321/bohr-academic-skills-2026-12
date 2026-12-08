# Research-Question-Driven Iterative Search (`challenge-e7598a44`)

本 Skill 面向 **科研检索｜科研问题驱动检索（`challenge-e7598a44`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的 PICO/PECO 结构化问题拆解、零遗漏分面布尔映射（分面内 `OR` 扩展、跨分面 `AND` 交集）、多轮召回/精确率权衡诊断、记录级分面覆盖矩阵（`satisfies_all_required_facets` vs `missing_facets`）与可复核停止条件判定工具链，严防“丢分面、空转充进展、忽视冲突、或编造实时全网召回与人工定稿”。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步精简协议：PICO 拆解、零丢面布尔映射、轮次诊断、非死锁校验 |
| `README.md` | 无依赖 | 资源清单、CLI 快速调用、输入输出契约与异常处置表 |
| `references/question-search-playbook.md` | 无依赖 | PICO/PECO 拆解、零丢面布尔子句、召回/精确率诊断与收敛细则 |
| `references/convergence-rules.json` | 无依赖 | 机器可读子问题覆盖状态、停止条件与收敛阈值字典 |
| `references/config-schema.json` | 无依赖 | 规划审计器配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` PICO 拆解、轮次诊断与分面矩阵 Schema |
| `scripts/plan_and_audit_search.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点多格式输入（`.json`/`.jsonl`/`.csv`/`.tsv`/`.ris`/`.bib`/`.pdf`），生成 PICO 分面矩阵、轮次诊断与改写建议 |
| `scripts/validate_question_search.py` | Python 3.9+ stdlib | 10 项确定性校验（非死锁：V2 建议进 `warnings[]` exit 0，致命错误 exit 1） |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端问题驱动检索示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式说明，非正式案例答案） |
| `tests/test_question_search_skill.py` | Python 3.9+ stdlib | 单元测试 + V2 PICO/分面矩阵测试 + 10 项负向对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/plan_and_audit_search.py \
  --input-dir /input \
  --out /app/work/question_search_audit.json \
  --md-out /app/work/question_search_report.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_question_search.py \
  --case-json /input/case.json \
  --audit-json /app/work/question_search_audit.json \
  --out-dir /app/output \
  --input-dir /input \
  --out /app/work/validation_report.json
```
