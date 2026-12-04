# Evidence-Driven Academic Writing (`challenge-b810ef56`, V2)

本 Skill 面向 **写作05｜文献证据驱动写作（`challenge-b810ef56`）**，提供零第三方依赖（Python 3.9+ 标准库）的自动路径发现、文献证据块/研究设计/DOI/样本量一键索引、认识论限定语自动校准（防止观察性队列/仅有摘要过度断言因果）、动态适配 `output_contract` 的 `/app/output/result.json` 构建器以及零死锁核验器。

---

## 1. 资源清单（v2.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | 4 步双语证据驱动写作协议（明确交付 `/app/output/result.json` 与动态契约字段） |
| `README.md` | 无 | 交付说明、CLI 命令、强度分级与自查清单 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/evidence-grading-playbook.md` | 无 | 证据强度分级（High/Moderate/Low/Very Low）、限定语校准与冲突/二手转引处置规则 |
| `references/config-schema.json` | 无 | 运行配置 Schema |
| `references/output-schema.json` | 无 | `claim_list`、`evidence_table`、`deliverable` 与 `output_contract` 输出 Schema |
| `scripts/extract_evidence_corpus.py` | Python 3.9+ stdlib | 自动发现 `/input`/`./input`/`.`，抽取文献分块、研究设计、推荐等级与限定语指南 |
| `scripts/build_evidence_deliverable.py` | Python 3.9+ stdlib | 一键生成 `/app/output/result.json` 与 `.md`，支持自动抽提论断-证据链与限定语校准 |
| `scripts/verify_claim_grounding.py` | Python 3.9+ stdlib | 零死锁核验器：仅致命契约/空交付/错 `case_id`/占位符 `exit 1`，其余入 `warnings` |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成端到端示例说明 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（`synthetic_example: true`） |
| `tests/test_writing05.py` | Python 3.9+ stdlib | 合规性、自动校准、致命与警告双轨负向单测 |

---

## 2. 运行命令

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_evidence_corpus.py \
  --out /app/work/evidence_corpus.json --md-out /app/work/evidence_corpus.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_evidence_deliverable.py \
  --corpus /app/work/evidence_corpus.json \
  --draft /app/work/draft_manuscript.md --out-dir /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_claim_grounding.py \
  --corpus /app/work/evidence_corpus.json \
  --out-dir /app/output --report /app/work/validation_report.json
```
