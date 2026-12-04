# Research-Question-Driven Iterative Search (`challenge-e7598a44`)

本 Skill 面向 **科研检索｜科研问题驱动检索（`challenge-e7598a44`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的复杂科研问题结构化拆解、依赖感知查询规划、受控术语扩展、多轮迭代检索边际收益跟踪与可复核停止条件判定工具链，严防“一条关键词打天下、关键子问题遗漏、多轮检索不收敛、把空转当作进展以及编造实时全网召回或人工定稿”。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步科研问题拆解、查询规划、多轮迭代与停止判定协议 |
| `README.md` | 无依赖 | 资源清单、CLI 快速调用、输入输出契约与异常处置表 |
| `references/question-search-playbook.md` | 无依赖 | 六要素拆解（对象/机制/方法/时间/比较/证据）、依赖规划、收敛判据与冲突处置细则 |
| `references/convergence-rules.json` | 无依赖 | 机器可读子问题覆盖状态、停止条件与收敛阈值字典 |
| `references/config-schema.json` | 无依赖 | 规划审计器配置 Schema（最小覆盖率、空转忍耐轮数、标题去重阈值） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 子问题拆解、轮次演进与证据矩阵 Schema |
| `scripts/plan_and_audit_search.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 研究问题、文献与检索轮次，生成子问题拆解骨架、去重命中与轮次边际增量审计 |
| `scripts/validate_question_search.py` | Python 3.9+ stdlib | 10 项确定性输出校验：子问题六要素完整、子问题-证据全覆盖、边际收益诚实、逐字证据接地、防实时/人工签字编造 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端问题驱动检索示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式说明，非正式案例答案） |
| `tests/test_question_search_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点科研问题、检索轮次与文献证据，生成子问题拆解与多轮增量审计骨架
python3 -B /skills/weekly-skill/scripts/plan_and_audit_search.py \
  --input-dir /input \
  --out /app/work/question_search_audit.json \
  --md-out /app/work/question_search_report.md

# 2. 基于 question_search_audit.json 补全子问题对齐、停止理由与逐字依据，写入 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_question_search.py \
  --case-json /input/case.json \
  --audit-json /app/work/question_search_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 某一关键子问题无命中或仅部分命中 | `coverage_status in {"partial_gap", "unsupported_in_snapshot"}` | 写入 `uncertainties` 并给出定向改写查询或 `manual_review_target`，禁止宣称“全部证据已充分” |
| 多轮补检连续零新增有效命中 | `is_diminishing_return == true`（`new_evidence_hits == 0`） | 触发收敛停止或策略切换，禁止把空转轮次计为新证据进展 |
| 不同文献对同一子问题结论冲突 | `coverage_status == "conflicting_evidence"` | 同时保留正反双方 `supporting_paper_ids` 与逐字摘录，标为冲突待人工仲裁 |
| 存在合成重复导出或冲突夹具 | `is_synthetic_fixture == true` | 仅作待审计输入夹具处理，不将其冒充为正式答案或真实人工评审 |
| 有限快照无实时在线检索 | 本地快照无实时远程响应 | 声明 `live_database_recall: "not_checked_offline"` 与 `human_review_fabricated: false` |
