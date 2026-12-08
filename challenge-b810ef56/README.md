# Evidence-Driven Academic Writing (`challenge-b810ef56`, V2.1)

本 Skill 面向 **写作05｜文献证据驱动写作（`challenge-b810ef56`）**，提供零第三方依赖（Python 3.9+ 标准库）的文献证据索引、严格论断—证据绑定矩阵（`claim_id -> supporting_record_ids + verbatim_excerpt + locator`）、认识论模态分级校准（仅 RCT/荟萃共识可用强因果，单一观察/预印本严禁因果升级）、冲突与阴性证据强制平衡综合以及无占位/无元前缀的投稿级成稿交付。

---

## 1. 资源清单（v2.1.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | 4 步证据驱动写作协议（精简合规，交付 `/app/output/result.json`） |
| `README.md` | 无 | 交付说明、CLI 命令、模态校准与冲突平衡规则 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/evidence-grading-playbook.md` | 无 | 证据强度与认识论模态矩阵、反樱桃采摘与反元前缀规范 |
| `references/config-schema.json` | 无 | 运行配置 Schema |
| `references/output-schema.json` | 无 | `claim_list`、`claim_evidence_matrix`、`evidence_table` 输出 Schema |
| `scripts/extract_evidence_corpus.py` | Python 3.9+ stdlib | 抽取文献分块、研究设计（先识别预印本/对比语境防误判）、模态等级与正阴性冲突线索 |
| `scripts/build_evidence_deliverable.py` | Python 3.9+ stdlib | 构建绑定矩阵、因果去升级校准、自动平衡被遗漏阴性研究并输出投稿级成稿 |
| `scripts/verify_claim_grounding.py` | Python 3.9+ stdlib | 非死锁核验器：致命契约/空交付/错 `case_id`/占位符 `exit 1`，其余建议项入 `warnings` |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成端到端示例说明 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（`synthetic_example: true`） |
| `tests/test_writing05.py` | Python 3.9+ stdlib | 合规性、设计分级防误判、因果校准、反樱桃采摘、元前缀拦截与双轨单测 |

---

## 2. 运行命令

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_evidence_corpus.py \
  --input-dir /input --out /app/work/evidence_corpus.json --md-out /app/work/evidence_corpus.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_evidence_deliverable.py \
  --corpus /app/work/evidence_corpus.json --draft /app/work/draft_manuscript.md --out-dir /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_claim_grounding.py \
  --case-json /input/case.json --corpus /app/work/evidence_corpus.json \
  --out-dir /app/output --report /app/work/validation_report.json
```
