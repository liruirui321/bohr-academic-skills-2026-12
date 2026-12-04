# Introduction & Related Work Writer (`product-arena-04-4b82ad21`, V2)

本 Skill 面向 **写作08｜引言与相关工作写作（`product-arena-04-4b82ad21`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的自动路径发现、5 维相关工作对比矩阵构建（`problem_setting` / `method_route` / `dataset` / `metric` / `limitation`）、空白-贡献可追溯映射、空转套话与流水账拦截、引文与数值保真校验及零死锁输出校验。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步双语引言与相关工作写作协议、反套话/流水账与反编造引用红线 |
| `README.md` | 无依赖 | 资源清单、快速调用命令、异常恢复表 |
| `references/intro-playbook.md` | 无依赖 | 四大目标规范、路线分组维度、空白推导与贡献绑定细则 |
| `references/cliche-and-structure-rules.json` | 无依赖 | 机器可读套话正则表、四大支柱与空白依据枚举 |
| `references/config-schema.json` | 无依赖 | 配置参数 Schema（禁空转开头、路线分组、贡献锚点绑定） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化输出契约 Schema |
| `scripts/audit_intro_materials.py` | Python 3.9+ stdlib | 自动发现输入、构建 5 维对比矩阵与空白-贡献追溯映射、输出 `intro_skeleton.json` |
| `scripts/validate_intro_output.py` | Python 3.9+ stdlib | 零死锁校验器：仅致命契约/空交付/错 `case_id`/占位符 `exit 1`，其余入 `warnings` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端使用示例（非正式案例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明） |
| `tests/test_intro_skill.py` | Python 3.9+ stdlib | 单元测试 + 矩阵/流水账/致命与警告负向测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 自动发现输入、构建 5 维对比矩阵与骨架
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --out /app/work/intro_audit.json \
  --skeleton-out /app/work

# 2. 按四支柱生成无套话、非流水账成稿及 /app/output/result.json（动态包含 output_contract 字段）

# 3. 运行零死锁输出校验（exit 0 通过）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_intro_output.py \
  --audit-json /app/work/intro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 文献库为空或仅有摘要/无原文 | `library_empty == true` | 如实记录在 `uncertainties` 并标为 `partial`/`cannot_determine`，严禁凭记忆补造引用 |
| 稿件含空转套话或按年份流水账罗列 | `cliches_detected_in_input_draft` / `chronological_listing_risk` | 改写为技术约束切入与 5 维技术路线横向对比 |
| 贡献表述无正文方法/图表依据或数值漂移 | `warnings` 提示未验证锚点或数值漂移 | 对齐实际 `Section`/`Table`/`Fig.` 锚点并保留原始数值与单位 |
| 缺少明确科研边界或研究空白证据不足 | `basis_type == "author_judgment"` | 显式标注 `author_judgment` 并写入 `uncertainties` |
