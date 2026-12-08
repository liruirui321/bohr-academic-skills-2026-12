# Introduction & Related Work Writer (`product-arena-04-4b82ad21`)

本 Skill 面向 **写作08｜引言与相关工作写作（`product-arena-04-4b82ad21`）**，提供零第三方依赖（Python 3.9+ 标准库）的 CARS 三步式引言架构、多维相关工作对比矩阵、流水账与无根据最高级拦截、空白—引文逐字溯源与贡献—锚点对齐流程，聚焦 **立得住、分得清、说得实、对得上**。

---

## 1. 资源清单（v2.1.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步 CARS 三步式引言与主题分组相关工作写作协议 |
| `README.md` | 无依赖 | 资源清单、快速调用命令、异常恢复表 |
| `references/intro-playbook.md` | 无依赖 | CARS 三步规范、多维对比分组、反流水账与反最高级细则 |
| `references/cliche-and-structure-rules.json` | 无依赖 | 套话正则、最高级拦截正则、CARS 步与 5 维对比轴枚举 |
| `references/config-schema.json` | 无依赖 | 配置参数 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化输出契约 Schema |
| `scripts/audit_intro_materials.py` | Python 3.9+ stdlib | 盘点文献与锚点、构建 CARS 骨架与 5 维对比矩阵、检测套话/流水账/无据最高级/悬空引用 |
| `scripts/validate_intro_output.py` | Python 3.9+ stdlib | 非死锁校验：致命契约/空交付/错 `case_id`/占位符/编造引用 `exit 1`，建议项入 `warnings` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端使用示例（非正式案例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明） |
| `tests/test_intro_skill.py` | Python 3.9+ stdlib | 单元测试 + CARS/矩阵/流水账/最高级/致命与警告测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点文献、构建 CARS 骨架与 5 维对比矩阵、扫描套话/流水账/最高级
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --input-dir /input \
  --out /app/work/intro_audit.json

# 2. 按 CARS 三步与主题多维分组生成成稿及 /app/output/result.json

# 3. 运行非死锁输出校验（exit 0 通过）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_intro_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/intro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 文献库为空或 PDF 不可读 | `library_empty == true` 或 `unreadable_files` 非空 | 写入 `uncertainties` 并标为 `partial`/`cannot_determine`，严禁凭记忆补造引用 |
| 稿件含空转套话或流水账 | `cliches_detected_in_input_draft` / `laundry_list_risk_in_draft` | 改为具体技术瓶颈切入，按方法/应用维度横向比较 |
| 稿件含无依据最高级 | `unsupported_superlatives_in_draft` | 删除或限定作用域；除非 `/input` 全库明确证实否则禁用 `"first ever"`/`"前所未有"` |
| 贡献无锚点或引用越界 | `cited_ref_ids` 越界或 `anchor_verified_in_source != true` | 拦截编造引用键（fatal `exit 1`），无实证锚点的贡献标待确认 |
