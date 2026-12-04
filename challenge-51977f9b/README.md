# Systematic Literature Review Auditor (`challenge-51977f9b`, v2.0.0)

本 Skill 面向 **文献综述｜系统性文献综述（`challenge-51977f9b`）**，提供零第三方强制依赖（Python 3.9+ 标准库，`pdftotext` + `fitz` 自动回退）的多源文献自动盘点、PICO/PECOS 与研究特征提取、偏倚风险（RoB）线索与跨研究冲突对识别、条款化纳排锁定、双阶段（题录/全文）筛选流守恒及非死锁交付校验，重点杜绝：**检索式退化、标准中途悄悄放宽、排除理由缺失、质量评价空泛、论断无原文定位及隐瞒冲突证据**。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步中英双语系统性文献综述协议与防越界/防死锁指南 |
| `README.md` | 无依赖 | 资源清单、自动发现 CLI 调用步骤、非死锁校验规则与异常处理表 |
| `references/sr-protocol-playbook.md` | 无依赖 | PICO/PECOS 拆解、纳排优先级、PRISMA 守恒、V2 非死锁模型与偏倚评价细则 |
| `references/ie-and-rob-taxonomy.json` | 无依赖 | 机器可读纳排原因码、RoB 维度、结局方向枚举与不确定性分类表 |
| `references/config-schema.json` | 无依赖 | 综述审计器配置 Schema（去重阈值、双人分歧标记、局部边界开关） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化综述结果与证据回链 Schema |
| `scripts/audit_systematic_review.py` | Python 3.9+ stdlib（自动探测 `pdftotext` / `fitz`） | `< 2s` 自动发现输入目录与多格式语料，去重并提取 PICO/RoB 线索、冲突证据对与 PRISMA 流计数 |
| `scripts/validate_sr_output.py` | Python 3.9+ stdlib | 非死锁校验器：仅对致命交付缺陷返回 `exit 1`，其余 PRISMA/RoB/回链诊断写入 `warnings[]` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例（含冲突证据与缺失全文示例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_sr_skill.py` | Python 3.9+ stdlib | Harbor 合规、多源筛选/PICO/RoB/冲突正测、缺失 `case.json` 韧性、致命失败与建议告警测试 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤（支持路径自动发现）

```bash
# 1. 自动盘点输入语料（自动探测 /input、/app/input、./input 或当前目录；缺失 case.json 不报错）
python3 -B /skills/weekly-skill/scripts/audit_systematic_review.py \
  --out /app/work/sr_audit.json \
  --md-out /app/work/sr_report.md

# 2. 结合 sr_audit.json 完成结构化检索式、纳排判定、RoB 多维评价与回链综合，
#    写入 /app/output/result.json 及 case.json output_contract 声明的所有文件/字段

# 3. 运行非死锁确定性校验（仅缺失/无效 result.json、空交付、case_id 不匹配、占位符残留触发 exit 1）
python3 -B /skills/weekly-skill/scripts/validate_sr_output.py \
  --audit-json /app/work/sr_audit.json \
  --out /app/work/validation_report.json
```

---

## 3. V2 核心升级与异常处理表

| 场景 / 机制 | 自动识别信号 | 处置与恢复策略 |
| --- | --- | --- |
| 自动发现与缺失 `case.json` | 未显式传 `--input-dir` / `--case-json` | 按 `/input` → `/app/input` → `./input` → `cwd` 探测；缺失 `case.json` 时平稳降级并跳过契约比对 |
| 多格式语料解析（`< 2s`） | `.pdf`/`.txt`/`.md`/`.jsonl`/`.bib`/`.ris`/`.csv`/`.tsv`/`.json` | PDF 先用 `pdftotext` 后备 `fitz`；统一提取 `study_design`、`sample_size_mentions`、`outcome_direction` 与 RoB 线索 |
| 跨研究冲突检测 | `conflicting_evidence_candidates[]` 非空 | 在 `result.conflicting_evidence[]` 对比设计类型、样本量与 RoB 维度，禁止只报单一正面结论 |
| 全文不可得 / 付费墙 | `unavailable_fulltext_ids[]` 非空 | 保留 `E_UNAVAILABLE_FULLTEXT` 并记入 `uncertainties[]`，严禁静默删行 |
| 非死锁校验 | `critical_errors[]` vs `warnings[]` | 仅 4 类致命缺陷返回 `exit 1`；PRISMA/RoB/逐字引用偏差进入 `warnings[]`（`exit 0`），消除无休止脚本重试死循环 |
