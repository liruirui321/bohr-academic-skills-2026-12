# Systematic Literature Review Auditor (`challenge-51977f9b`)

本 Skill 面向 **文献综述｜系统性文献综述（`challenge-51977f9b`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的检索式结构化审计、条款化纳排锁定、双阶段（题录/全文）筛选流守恒核对、多维度质量评价及证据回链综述校验流程，重点杜绝：**检索式退化为关键词串、筛选中途悄悄放宽标准、排除理由缺失、质量评价空泛、论断无原文定位** 五类常见失效。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步系统性文献综述标准流程与不可越界红线 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常处理表 |
| `references/sr-protocol-playbook.md` | 无依赖 | PICO/PECOS 拆解、纳排条款优先级、PRISMA 计数守恒与偏倚评价细则 |
| `references/ie-and-rob-taxonomy.json` | 无依赖 | 机器可读纳排原因码、偏倚风险维度与不确定性分类表 |
| `references/config-schema.json` | 无依赖 | 综述审计器配置 Schema（去重阈值、双人分歧标记、局部边界开关） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化综述结果与证据回链 Schema |
| `scripts/audit_systematic_review.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 多源题录与全文，去重并校验检索式、纳排守恒与质量评价缺口 |
| `scripts/validate_sr_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：流计数守恒、逐条排除条款、多维质量证据、逐字回溯与防越界检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_sr_skill.py` | Python 3.9+ stdlib | 单元测试 + 9 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点 /input 题录、检索策略、纳排日志与质量评价字段
python3 -B /skills/weekly-skill/scripts/audit_systematic_review.py \
  --input-dir /input \
  --out /app/work/sr_audit.json \
  --md-out /app/work/sr_report.md

# 2. 基于 sr_audit.json 完成逐条纳排、质量评价与证据回链综合，输出 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_sr_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/sr_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 检索结果为空或数据库超时 | `identified_raw == 0` 或 `source_status=timeout` | 标记 `status: "partial"`/`"cannot_determine"`，保留原始检索式并写明未完成库与重试建议 |
| 全文不可得 / 付费墙 | `fulltext_status=unavailable` | 在 `fulltext_assessed` 后单列 `E_UNAVAILABLE` 并保留在排除清单，严禁静默删除 |
| 纳排条款中途冲突或双人分歧 | 同一记录出现相反判定或 `disagreement: true` | 写入 `uncertainties[]` (`screening_disagreement`) 并标明 `manual_review_target`，按事先优先级仲裁 |
| 纳入文献证据相互矛盾 | 同一研究问题下正反结论共存 | 写入 `conflicting_evidence[]`，对比样本量、设计与质量等级，严禁只报支持性结论 |
| 仅给定有限本地语料 | 无在线实时库访问日志 | 如实记录 `corpus_boundary: "local_bounded_sources"`，禁止宣称已覆盖全球全部文献 |
