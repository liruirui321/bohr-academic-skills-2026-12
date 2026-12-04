# Literature Data Cleaning & Standardization (`challenge-f4bca185`)

本 Skill 面向 **科研阅读｜文献数据清洗与标准化（`challenge-f4bca185`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的文献抽取数据清洗与溯源审计流程，围绕 **规得齐、换得准、合得对、追得回** 四大核心准则，确保 **不同条件/来源上下文不误并、字面换算不替代科学冲突裁决、缺值不编造、未知单位不瞎猜**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步文献数据清洗与标准化协议及防误并/防补造红线 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/data-cleaning-playbook.md` | 无依赖 | 规则优先级、复合单位与区间换算规范、重复抽取 vs 重复实验判定、科学冲突处理边界 |
| `references/cleaning-rules.json` | 无依赖 | 编号清洗规则库（`R001`–`R025`）：字段映射、单位换算公式、区间解析、冲突与去重规则 |
| `references/config-schema.json` | 无依赖 | 清洗器配置 Schema（禁止缺失插补、禁止跨条件合并、科学冲突容差阈值） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 清洗表、行级变更日志、待人工确认清单与溯源 Schema |
| `scripts/clean_literature_data.py` | Python 3.9+ stdlib（支持 CSV/TSV/JSON/JSONL/XLSX） | 保留行身份与原值、对齐列名、执行编号单位/区间换算、隔离未知单位、上下文安全去重、识别科学冲突并导出 CSV/JSON/变更日志 |
| `scripts/validate_cleaning_output.py` | Python 3.9+ stdlib | 10 项确定性校验：行身份守恒、原值不可篡改、缺值零插补、跨条件禁合并、变更规则可追溯、未知单位与科学冲突诚实标出 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_cleaning_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 运行端到端确定性清洗，生成标准化 CSV 与行级变更日志
python3 -B /skills/weekly-skill/scripts/clean_literature_data.py \
  --input-dir /input \
  --out-json /app/work/cleaned_bundle.json \
  --out-csv /app/output/cleaned_data.csv \
  --md-out /app/work/cleaning_report.md

# 2. 基于 cleaned_bundle.json 组装 /app/output/result.json（含证据回溯与待确认清单）

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json \
  --cleaned-bundle /app/work/cleaned_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 未知或量纲不兼容单位 | 单位不在 `cleaning-rules.json` 或维度冲突 | `normalized_value` 保持 `null`，标 `unknown_unit` 入 `pending_review` 与 `uncertainties` |
| 缺失值（`NA`/`NR`/`—`/空串） | 原始单元格为空或未报告标记 | 严格保留 `null` 与 `is_missing: true`，严禁均值/插值补造 |
| 同义重复抽取 vs 不同实验条件 | `condition_signature` 或 `source_doc` 不同 | 仅在条件与来源上下文完全一致时合并重复抽取；不同条件严禁合并 |
| 科学冲突（同条件同指标数值矛盾） | 同 `(entity, metric, condition_signature)` 数值差异超容差 | 同时保留冲突行并标 `scientific_conflict` 交人工裁决，不用字面换算覆盖 |
| 编码错乱或未映射列名 | `\ufffd` / 无法映射至标准字段字典 | 记录 `unmapped_columns` 与编码警告至 `uncertainties`，保留原字段值 |
