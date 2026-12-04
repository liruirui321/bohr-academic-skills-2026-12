# Multi-Database Federated Search & Merge Provenance (`challenge-5c918ff0`)

本 Skill 面向 **科研检索｜多数据库联合检索（`challenge-5c918ff0`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多源检索编排记录、跨库字段标准化映射、可解释跨库去重、确定性冲突消解与逐字段来源回溯工具链，严防“机械复制同检索式、重复计数、字段来源不可追、缺失与未知混淆、静默吞掉单库失败或宣称实时全网覆盖”。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步多库编排、字段归一、去重合并、来源回溯与降级协议 |
| `README.md` | 无依赖 | 资源清单、CLI 快速调用、输入输出契约与异常恢复表 |
| `references/multidb-playbook.md` | 无依赖 | 多库语法适配、字段优先级消解、缺失/未知语义与失败降级细则 |
| `references/field-mapping-rules.json` | 无依赖 | 机器可读跨库字段映射表、优先级顺序与降级状态枚举 |
| `references/config-schema.json` | 无依赖 | 合并器配置 Schema（相似度阈值、ID 冲突保护、来源优先级覆盖） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 联合检索合并集与逐字段溯源 Schema |
| `scripts/merge_multidb.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 Crossref/EuropePMC/出版商/CSV/PDF/增量导入状态，完成字段归一、去重合并、冲突记录与单库独有覆盖统计 |
| `scripts/validate_multidb_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：总数守恒、逐字段 `field_provenance` 完整、冲突无静默、降级诚实、逐字证据接地 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题多库联合检索示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式说明，非正式案例答案） |
| `tests/test_multidb_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点多源响应与增量状态，执行字段标准化、跨库去重与逐字段来源合并
python3 -B /skills/weekly-skill/scripts/merge_multidb.py \
  --input-dir /input \
  --out /app/work/multidb_merge.json \
  --md-out /app/work/multidb_report.md

# 2. 基于 multidb_merge.json 完善多源覆盖分析与证据溯源，写入 /app/output/result.json

# 3. 运行 10 项确定性校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_multidb_output.py \
  --case-json /input/case.json \
  --merge-json /app/work/multidb_merge.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 某数据库限流、超时或不可用 | `degradation_status in {"rate_limited", "unavailable", "partial_timeout"}` | 在 `source_execution_log` 与 `uncertainties` 显式写明缺口库及未覆盖范围，禁止静默忽略 |
| 跨库同文献关键字段冲突（如年份/期刊不同） | `field_conflicts[]` 非空 | 按 `field-mapping-rules.json` 优先级选值并保留冲突原值，写入 `manual_arbitration_queue` |
| 同 DOI/PMID 但标题完全不符 | 同 ID 下标题 Jaccard < 0.55 | 阻止合并，标为 `identifier_conflict` 并写入 `uncertainties` |
| 字段在源库缺失 vs 解析未知 | 原响应无该键 vs 值为畸形/不可解析 | 分别标注 `missing_in_source` 与 `unknown_unparsed`，禁止猜测补值 |
| 本地增量导入与在线数据库混淆 | 存在 `incremental_import_states` 或本地快照 | 单独统计 `import_states`，声明 `live_remote_coverage: "not_checked_offline"` |
