# Literature Discovery & Incremental Tracker (`challenge-1e85736f`)

本 Skill 面向 **科研检索｜最新文献发现与追踪（`challenge-1e85736f`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的订阅水位对齐、时间窗与延迟入库识别、跨源去重与版本链合并（预印本→正式版/修订/撤稿）、幂等提醒生成与 10 项闭环校验流程。重点杜绝四类典型失效：**把一次性检索伪装成增量追踪、把延迟入库旧文当成最新发现、跨源/多版本重复提醒、宣称无法验证的全网最新覆盖**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步增量追踪协议、版本链判定规则与红线约束 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/tracking-playbook.md` | 无依赖 | 水位快照、UTC 时间窗、延迟入库判别、预印本合并与幂等重跑细则 |
| `references/update-taxonomy.json` | 无依赖 | 机器可读增量分类词表（7 类更新状态、告警动作与抑制条件） |
| `references/config-schema.json` | 无依赖 | 追踪器配置 Schema（时间窗容差、模糊标题阈值、幂等键规则） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化增量清单、提醒与证据溯源 Schema |
| `scripts/track_literature_updates.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 本地文献、Crossref/EuropePMC/出版商响应与增量状态，计算水位差量与版本链 |
| `scripts/validate_tracking_output.py` | Python 3.9+ stdlib | 10 项确定性校验：计数守恒、防重复漏推、延迟旧文拦截、幂等键完整、逐字证据回溯、防虚假全网声称 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_tracking_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入文件、比对历史快照水位、识别跨源重复与版本升级
python3 -B /skills/weekly-skill/scripts/track_literature_updates.py \
  --input-dir /input \
  --out /app/work/tracking_analysis.json \
  --md-out /app/work/tracking_report.md

# 2. 基于 tracking_analysis.json 核验摘要证据与不确定性，写入 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_tracking_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/tracking_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 预印本与正式版同窗或跨窗并存 | `arxiv_base_id` 相同或标题/作者/年份高度重合但 `venue`/`doi` 升级 | 归类为 `version_update`，合并为同一 `canonical_key` 并保留 `preprint -> published` 链路 |
| 延迟入库旧文献混入新窗口 | `published_date < window_start` 且 `indexed_date` 落入当前窗口 | 标为 `delayed_ingest_backfill`，禁止伪装成最新发表，按配置决定是否低噪提示 |
| 撤稿或勘误信号 | `status` 含 `retracted`/`withdrawn`/`erratum` | 标为 `retraction_or_erratum`，置顶提醒并写入 `uncertainties` |
| 上游接口限流或字段缺失 | 响应含 `rate_limit`/`429`/`timeout` 或缺失日期 | 记入 `retry_ledger` 与 `uncertainties`，保留已完成部分并标注 `status="partial"` |
| 离线快照与真实增量边界 | 存在 `incremental_import_states` 或无实时远程响应 | 区分 `organizer_local_import` 与 `query_feed`，声明 `live_remote_coverage: "not_checked_offline"` |
