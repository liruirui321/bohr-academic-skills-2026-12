# Systematic Search & Screening Auditor (`challenge-5b90f5e9`)

本 Skill 面向 **科研检索｜系统性文献检索与纳排筛选（`challenge-5b90f5e9`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的检索协议盘点、可解释去重合并、全量题录逐条纳排筛选（结构化理由码 + 逐字依据片段）、双人分歧分类仲裁与 PRISMA 计数闭合审计工具链，杜绝**标准漂移、理由写“不相关”、误并不同研究、掩盖双人分歧、计数不闭合及编造人工定稿/全网召回**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步系统性检索、去重、纳排筛选、分歧仲裁与审计协议 |
| `README.md` | 无依赖 | 资源清单、CLI 快速调用、输入输出契约与异常处置表 |
| `references/screening-playbook.md` | 无依赖 | 标准版本冻结、去重判据、纳排边界、分歧分类与人工确认规则 |
| `references/screening-taxonomy.json` | 无依赖 | 机器可读纳排理由码字典与双人分歧类型枚举 |
| `references/config-schema.json` | 无依赖 | 筛选审计配置 Schema（标题相似度阈值、双人冲突策略、严格摘要检查） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` PRISMA 流量闭合与逐条筛选审计 Schema |
| `scripts/audit_screening.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 题录与合成重复/冲突夹具、执行可追溯去重、识别双人冲突并生成闭合计数骨架 |
| `scripts/validate_screening_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：PRISMA 计数守恒、理由码合法性、全量覆盖、逐字依据接地、防编造人工确认/实时召回 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端系统筛选示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_screening_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入题录、执行可追溯去重与冲突检测，生成 PRISMA 计数基线
python3 -B /skills/weekly-skill/scripts/audit_screening.py \
  --input-dir /input \
  --out /app/work/screening_audit.json \
  --md-out /app/work/screening_report.md

# 2. 基于 screening_audit.json 完成全量逐条纳排与仲裁说明，写入 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_screening_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/screening_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 摘要为空或缺失关键判定信息 | `abstract` 为空且标题不足以排除 | 判为 `uncertain_needs_human_review`（`EXC_INSUFFICIENT_ABSTRACT_NEEDS_FULLTEXT` 仅作待核建议），写入 `human_confirmation_queue` |
| DOI 相同但标题明显不同 | 同 DOI 下标题 Jaccard < 0.55 | 阻止自动合并，标记 `identifier_conflict` 交人工核对 |
| 双人标注意见冲突 | `reviewer_a.decision != reviewer_b.decision` | 保留双方原始意见与 `conflict_type`，给出明确仲裁依据或转入人工仲裁队列，禁止简单平均 |
| 筛选途中标准变更 | 存在多版 `criteria_version` | 强制绑定最新版本 `criteria_version` 并记录受影响需重筛的条目 |
| 有限快照与合成输入夹具 | 本地离线题录或含 `synthetic` 标注的冲突/重复夹具 | 诚实声明 `live_database_recall: "not_claimed_finite_snapshot"`，不将输入夹具当作预设答案，不编造人类评审签字 |
