# Research Topic & Novelty Evaluator (`challenge-041f89c5`)

本 Skill 面向 **文献综述｜科研选题与创新性评估（`challenge-041f89c5`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的可证伪问题拆解、已有工作可比性矩阵、分维度创新性边界判定、前提条件核查式可行性评估及反方证据登记校验流程，重点杜绝：**把“本地没检索到”写成“尚无人研究”、把场景迁移包装成方法/理论创新、可行性只写一句“技术路线可行”、以及只报支持性证据忽略冲突结论** 四类典型失效。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步科研选题拆解、创新边界判定与条件可行性评估协议 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/topic-evaluation-playbook.md` | 无依赖 | 可证伪表述规范、可比性口径、防全球新颖性越界及前提核查规则 |
| `references/novelty-feasibility-taxonomy.json` | 无依赖 | 机器可读创新类型、新颖性判定等级、前提核查状态与不确定性字典 |
| `references/config-schema.json` | 无依赖 | 选题评估审计器配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 问题拆解、对比矩阵、创新判定与可行性 Schema |
| `scripts/audit_topic_proposal.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点选题方案与先验文献集，提取任务/方法/数据/指标对比字段并提示缺项与冲突信号 |
| `scripts/validate_topic_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：可证伪五要素、矩阵字段对齐、创新边界、前提来源标签、逐字回溯与防越界检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_topic_skill.py` | Python 3.9+ stdlib | 单元测试 + 9 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点选题提案、已有文献记录与前提约束
python3 -B /skills/weekly-skill/scripts/audit_topic_proposal.py \
  --input-dir /input \
  --out /app/work/topic_audit.json \
  --md-out /app/work/topic_report.md

# 2. 输出结构化选题与创新性评估至 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_topic_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/topic_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 已有文献数量过少或检索为空 | `prior_work_count < 2` | 判定新颖性时标为 `cannot_determine_from_local_corpus`，禁止断言“国际首次/尚无人研究” |
| 已有工作指标或数据集不可比 | `comparability_status != directly_comparable` | 强制填写 `incomparable_reason`，不得直接拼接跨数据集指标下结论 |
| 场景迁移被申报为方法创新 | `scenario_transfer` 与 `method_innovation` 混标 | 校验并拆清方法机制是否真有改动，否则按 `scenario_transfer` 边界归类 |
| 数据/算力/实验条件未在输入中验证 | 前提状态为 `explicit_assumption` 或 `missing_or_blocked` | 严禁标为 `unconditional_feasible`，须给出带条件可行结论与失败风险 |
| 正反实验结论相互冲突 | `conflicting_evidence[]` 存在相反结果 | 并列记录冲突文献与来源位置，在 `uncertainties[]` 说明取舍依据 |
