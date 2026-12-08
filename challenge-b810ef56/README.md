# Evidence-Driven Academic Writing (`challenge-b810ef56`, V2.2)

本 Skill 面向 **写作05｜文献证据驱动写作（`challenge-b810ef56`）**，提供零第三方依赖（Python 3.9+ 标准库）的文献证据索引、逐句论断—证据绑定、数值/单位/`[LOCKED]` 忠实校验、认识论模态校准（仅 RCT/荟萃共识可用强因果，单一观察/预印本严禁因果升级）、阴性/冲突证据强制保留以及无占位/无多余附属文件的投稿级成稿交付。

---

## 1. 资源清单（v2.2.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | 4 步证据驱动写作协议（精简合规，交付 `/app/output/result.json`） |
| `README.md` | 无 | 交付说明、自动探测路径、模态校准与冲突平衡规则 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/evidence-grading-playbook.md` | 无 | 证据强度与认识论模态矩阵、反樱桃采摘与反元前缀规范 |
| `references/config-schema.json` | 无 | 运行配置 Schema |
| `references/output-schema.json` | 无 | `claim_list`、`claim_evidence_matrix`、`evidence_table` 输出 Schema |
| `scripts/extract_evidence_corpus.py` | Python 3.9+ stdlib | 自动探测输入并抽取文献分块、研究设计、`[LOCKED]` 标记、模态等级与冲突线索；支持 `--emit-result` 契约脚手架 |
| `scripts/build_evidence_deliverable.py` | Python 3.9+ stdlib | 可选 JSON 契约与因果去升级/反樱桃采摘打包器 |
| `scripts/verify_claim_grounding.py` | Python 3.9+ stdlib | 非死锁核验器：校验顶层键白名单、附属文件洁净度、`case_id`、占位符及模态/数值/最高级警告 |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成端到端示例说明 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（`synthetic_example: true`） |
| `tests/test_writing05.py` | Python 3.9+ stdlib | 合规性、空目录/`.DS_Store` 回退、键白名单、因果校准、反樱桃采摘与双轨单测 |

---

## 2. 运行命令

所有脚本均按 `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]` 自动探测输入并跳过空目录或仅含 `.DS_Store` 等隐藏文件的目录：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_evidence_corpus.py \
  --out /app/work/evidence_corpus.json --md-out /app/work/evidence_corpus.md

# 基于 evidence_corpus.json 撰写证据支撑正文与绑定矩阵后，校验输出（exit 0 通过）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/verify_claim_grounding.py \
  --corpus /app/work/evidence_corpus.json --out-dir /app/output --report /app/work/validation_report.json
```
