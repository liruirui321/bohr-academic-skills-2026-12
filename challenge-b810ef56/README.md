# Evidence-Driven Academic Writing (`challenge-b810ef56`, Writing 05)

本 Skill 面向 **写作05｜文献证据驱动写作（`challenge-b810ef56`）**，提供零第三方依赖（Python 3.9+ 标准库）的文献证据抽取、论断切分与强度校准、以及“论断清单—证据表—成稿”三段式交付与 10 项确定性校验工具链。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | YAML frontmatter 与 5 步证据驱动写作规范 |
| `README.md` | 无 | 交付说明、CLI 命令、强度分级与自查清单 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/evidence-grading-playbook.md` | 无 | 证据强度分级（High/Moderate/Low/Very Low）、限定语校准与冲突/二手转引处置规则 |
| `references/config-schema.json` | 无 | 运行配置 Schema |
| `references/output-schema.json` | 无 | `claim_list`、`evidence_table`、`deliverable` 与 `output-contract` 输出 Schema |
| `scripts/extract_evidence_corpus.py` | Python 3.9+ stdlib | 抽取文献全文分块、研究设计类型、样本量、DOI、仅有摘要/预印本/撤稿线索 |
| `scripts/build_evidence_deliverable.py` | Python 3.9+ stdlib | 生成 `/app/output/result.json` 与 `/app/output/evidence_report.md` |
| `scripts/verify_claim_grounding.py` | Python 3.9+ stdlib | 10 项确定性核验：逐字摘录回查、DOI/数值校验、强度-语气校准门禁、冲突披露与诚实状态检查 |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成端到端示例说明 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（`synthetic_example: true`） |
| `tests/test_writing05.py` | Python 3.9+ stdlib | 合规性、正向端到端及 9 项负面拦截单测 |

---

## 2. 运行命令

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_evidence_corpus.py \
  --input-dir /input --out /app/work/evidence_corpus.json --md-out /app/work/evidence_corpus.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_evidence_deliverable.py \
  --case-json /input/case.json --corpus /app/work/evidence_corpus.json \
  --draft /app/work/draft_manuscript.md --bundle /app/work/evidence_bundle.json --out-dir /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_claim_grounding.py \
  --case-json /input/case.json --corpus /app/work/evidence_corpus.json \
  --out-dir /app/output --report /app/work/validation_report.json
```
