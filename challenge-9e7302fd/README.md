# Research Methodology & Statistical Review (`challenge-9e7302fd`)

本 Skill 面向 **论文质量审查｜研究方法与统计审查（`challenge-9e7302fd`）**，覆盖“研究设计—变量定义—统计方法—样本量与效能—结果报告”五大核心维度及题目要求的六大审查面，内置零外部依赖的确定性数理一致性核验与防幻觉审计脚本，输出逐条可回查、作者可直接逐条回复的 `result.json`。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步方法与统计审查协议、“未报告 vs 做错了”分流与严重度标定规范 |
| `README.md` | 无依赖 | 交付清单、CLI 调用与异常处理表 |
| `references/methodology-stats-playbook.md` | 无依赖 | 五维方法学清单、数理一致性规则、严重度矩阵与误报豁免指南 |
| `references/config-schema.json` | 无依赖 | 审查边界与数理校验开关 Schema |
| `references/output-schema.json` | 无依赖 | `result.json` 方法与统计审查输出 Schema |
| `scripts/inspect_methodology_stats.py` | Python 3.9+ 标准库（可选 `pdftotext`/`pdfinfo`） | 提取 PDF/DOCX/TXT/MD/CSV/JSON 原文与表格定位索引，识别研究设计/变量/统计检验/样本量信号，并运行确定性数理校验（点估计落出置信区间、比值 CI 跨 1 却称 p<0.05、k/n 百分比验算） |
| `scripts/audit_methodology_output.py` | Python 3.9+ 标准库 | 确定性审计：契约字段、六类通用面+五类方法学维度覆盖、逐字引文定位、数值防篡改、“未报告 vs 方法错误”防混淆、严重度纪律与可执行建议校验 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 完全合成的非泄题端到端操作示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成 `result.json` 输出样例 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 链接 |

---

## 2. 最小调用流程

```bash
# 1) 预检输入与数理一致性
python3 -B scripts/inspect_methodology_stats.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json

# 2) Agent 按 SKILL.md 输出 /app/output/result.json

# 3) 运行确定性审计直至 exit 0
python3 -B scripts/audit_methodology_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```

---

## 3. 异常识别与恢复表

| 异常情形 | 预检/审计信号 | 规范处置方式 |
| --- | --- | --- |
| 缺页/扫描 PDF/图表不可读 | `scanned_pages` 非空或统计表格缺失 | 将受影响位置写入 `uncertainties` 与 `unchecked_items`，`status.code` 设为 `partial` 或 `unable_to_determine`，不猜测统计值 |
| 点估计与 95% CI 或 p 值自相矛盾 | `math_consistency_alerts` 命中 `ESTIMATE_OUTSIDE_CI` 或 `CI_CROSSES_NULL_WITH_SIG_P` | 摘录原文定位与精确数值，归类为 `factual_error`（`reporting_contradiction`），给出重核原始模型输出的建议 |
| 仅未报告参数（如未写样本量公式或精确 p） | `reporting_gap_type == "not_reported"` | 归类为 `insufficient_evidence`（而非 `factual_error`），不把未披露直接判成计算错误 |
| 所有问题一律标“重大”或把建议标“致命” | `audit_methodology_output.py` 报错 `ADVISORY_CANNOT_BE_CRITICAL` 或缺 `severity_rationale` | 根据是否影响主结论/可复现性逐条标定严重度并补充依据 |
