# Citation Tracing & Related-Work Discovery (`challenge-60a8202d`)

本 Skill 面向 **科研检索｜引文追踪与关联文献发现（`challenge-60a8202d`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的跨库论文身份与版本归并、方向感知前/后向多跳引文图构建、共被引/文献耦合关联发现、可解释引用路径回溯与增量导入隔离工具链，杜绝**引用方向混淆、预印本/期刊版重复计数、同名误并、高被引噪声推荐以及编造实时在线引文或全文状态**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步种子追踪、身份归并、方向感知图谱构建与路径解释协议 |
| `README.md` | 无依赖 | 资源清单、CLI 快速调用、输入输出契约与异常处置表 |
| `references/citation-tracing-playbook.md` | 无依赖 | 前/后向多跳扩展、共被引/耦合关联、版本归并、剪枝与停止条件细则 |
| `references/edge-taxonomy.json` | 无依赖 | 机器可读引用边类型、网络角色与异常状态枚举 |
| `references/config-schema.json` | 无依赖 | 引文追踪器配置 Schema（最大跳数、标题相似度阈值、共被引最小交集） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 引文节点、有向边、路径解释与边界声明 Schema |
| `scripts/trace_citations.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点种子论文、Crossref/EuropePMC/出版商响应与保留引文图，归并版本并计算多跳路径与共被引/耦合关联 |
| `scripts/validate_citation_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：节点守恒、边方向与来源完整、路径连通性、逐字依据接地、防实时/最新性编造 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题种子引文追踪示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式说明，非正式案例答案） |
| `tests/test_citation_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 构建方向感知引文图、归并版本并生成多跳路径与关联发现骨架
python3 -B /skills/weekly-skill/scripts/trace_citations.py \
  --input-dir /input \
  --out /app/work/citation_trace.json \
  --md-out /app/work/citation_report.md

# 2. 基于 citation_trace.json 核对引用方向、网络角色与逐字依据，写入 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --case-json /input/case.json \
  --trace-json /app/work/citation_trace.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 新预印本无前向施引记录 | `forward_citation_count == 0` 且为预印本 | 在 `uncertainties` 标注预印本前向索引缺失，禁止宣称无后续研究 |
| 同一论文的预印本/会议/期刊版并存 | 同归一化标题或显式 `version_of` 关系 | 合并至同一 `canonical_node_id`，保留 `merged_versions` 证据，不重复计入节点数 |
| 同 DOI/PMID 但标题明显不符 | 同 ID 下标题 Jaccard < 0.55 | 阻止合并并标为 `identifier_conflict`，交人工核对 |
| 节点被撤稿或更正 | `retracted_or_corrected == true` | 在节点属性与 `uncertainties` 显式标注，不将其当作可靠方法出处 |
| 本地快照/保留引文图非实时全网 | 无实时远程 API | 声明 `live_remote_coverage: "not_checked_offline"` 与 `global_novelty_claim: false` |
