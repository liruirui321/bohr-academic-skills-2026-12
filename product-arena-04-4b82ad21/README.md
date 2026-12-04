# Introduction & Related Work Writer (`product-arena-04-4b82ad21`)

本 Skill 面向 **写作08｜引言与相关工作写作（`product-arena-04-4b82ad21`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的文献与正文锚点盘点、空转套话拦截、按技术路线分组对比、基于文献限制推导研究空白以及贡献—图表/实验逐条绑定校验流程，聚焦 **立得住、分得清、说得实、对得上** 四大核心指标。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步引言与相关工作写作协议、反套话与反编造引用红线 |
| `README.md` | 无依赖 | 资源清单、快速调用命令、异常恢复表 |
| `references/intro-playbook.md` | 无依赖 | 四大目标规范、路线分组维度、空白推导与贡献绑定细则 |
| `references/cliche-and-structure-rules.json` | 无依赖 | 机器可读套话正则表、四大支柱与空白依据枚举 |
| `references/config-schema.json` | 无依赖 | 配置参数 Schema（禁空转开头、路线分组、贡献锚点绑定） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化输出契约 Schema |
| `scripts/audit_intro_materials.py` | Python 3.9+ stdlib | 盘点文献库、方法/图表锚点、草稿套话与悬空引用键 |
| `scripts/validate_intro_output.py` | Python 3.9+ stdlib | 10 项确定性校验：反套话、路线分组、空白来源绑定、防编造引用、逐字溯源 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端使用示例（非正式案例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明） |
| `tests/test_intro_skill.py` | Python 3.9+ stdlib | 单元测试 + 11 项负向完整性测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入文献库、方法与实验图表锚点、草稿套话与悬空引用
python3 -B /skills/weekly-skill/scripts/audit_intro_materials.py \
  --input-dir /input \
  --out /app/work/intro_audit.json

# 2. 按四支柱生成可编辑引言与相关工作成稿及 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_intro_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/intro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 文献库为空或仅有摘要/无原文 | `library_empty == true` | 如实记录在 `uncertainties` 并标为 `partial`/`cannot_determine`，严禁凭记忆补造引用 |
| 稿件含“近年来受到广泛关注”等空转套话 | `CLICHE_PATTERNS` 命中 | 校验脚本直接拦截，改写为具体技术约束与研究脉络切入 |
| 相关工作按时间顺序逐篇流水账罗列 | 缺少 `comparison_dimension` 或 `tradeoffs_and_limitations` | 强制归并为技术路线/设定分组并提炼组内取舍与局限 |
| 贡献表述无正文方法/图表依据或引用未在文献库中 | `cited_ref_ids` 越界或 `anchor_verified_in_source != true` | 拦截编造引用键，无实证依据的贡献必须降级标注待作者确认 |
