# Academic Literature Search Planner (`challenge-a2909a72`)

本 Skill 面向 **科研检索｜学术文献检索（`challenge-a2909a72`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多轮查询规划与术语扩展、跨数据库（Crossref/EuropePMC/出版商/本地语料）联合去重、元数据冲突核验、基于研究分面的可解释排序与 10 项确定性输出校验流程。重点杜绝四类典型失效：**关键词残缺漏检、跨库重复计数与元数据覆盖、无来源可追溯的编造文献、宣称无法验证的全网检索覆盖率**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步多轮学术文献检索协议、跨库对齐规则与红线约束 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/search-playbook.md` | 无依赖 | 分面拆解、中英文术语扩展、跨库去重优先级、冲突核验与遗漏说明规范 |
| `references/facet-expansion-rules.json` | 无依赖 | 机器可读分面扩词与布尔查询构造规则（同义词、缩写、跨语言、字段限制） |
| `references/config-schema.json` | 无依赖 | 检索对齐器配置 Schema（模糊标题阈值、分面权重、导入隔离选项） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化检索结果、来源溯源与遗漏说明 Schema |
| `scripts/plan_and_align_search.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 本地检索输入与响应，扩展分面词表、去重对齐、冲突审计并排序候选文献 |
| `scripts/validate_search_output.py` | Python 3.9+ stdlib | 10 项确定性校验：命中守恒、来源定位完整、排序依据核验、冲突诚实披露、逐字证据回溯、防虚假全网声称 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_search_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入语料、拆解查询分面、跨库去重并生成排序候选与检索缺口报告
python3 -B /skills/weekly-skill/scripts/plan_and_align_search.py \
  --input-dir /input \
  --out /app/work/search_analysis.json \
  --md-out /app/work/search_report.md

# 2. 基于 search_analysis.json 补充摘要逐字证据与遗漏说明，写入 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_search_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/search_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 检索结果为空或接口限流/报错 | `results` 为空或响应含 `429`/`timeout`/`error` | 记入 `empty_or_error_rounds` 与 `uncertainties`，生成放宽字段/同义扩展的候选查询式（标注为未执行建议） |
| 跨库元数据冲突（DOI 同而年份/标题不同） | 同 `canonical_key` 在不同来源字段不一致 | 写入 `metadata_conflicts` 与 `uncertainties`，保留双方原始值与来源，禁止静默覆盖 |
| 缺失关键元数据（无 DOI/年份/作者） | `doi`/`year`/`authors` 为空 | 如实标注 `missing_fields`，降级采用标题-作者指纹对齐，严禁凭空补写 DOI 或年份 |
| 本地增量导入与主动检索混淆 | 输入存在 `incremental_import_states` | 在 `source_provenance` 中区分 `query_round` 与 `organizer_local_import` |
| 离线/有限语料无法覆盖全网 | 无实时远程检索响应 | 声明 `live_remote_coverage: "not_checked_offline"`，严禁声称全网查全 |
