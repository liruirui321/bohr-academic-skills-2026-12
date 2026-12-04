# Academic Literature Search Planner / 学术文献检索规划与去重 (`challenge-a2909a72`, V2)

本 Skill 面向 **科研检索｜学术文献检索（`challenge-a2909a72`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多分面布尔检索式与同义词/MeSH 矩阵生成、跨库（Crossref/EuropePMC/出版商/本地语料）联合去重、元数据冲突核验、可解释排序与非死锁诊断校验工具链。

---

## 1. 交付文件清单（V2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 双语（CN+EN）4 步学术文献检索与去重工作流 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |
| `references/search-playbook.md` | 无依赖 | 分面拆解、中英文术语扩展、跨库去重优先级、冲突核验与遗漏说明规范 |
| `references/facet-expansion-rules.json` | 无依赖 | 机器可读分面扩词与布尔查询构造规则 |
| `references/config-schema.json` | 无依赖 | 检索对齐器配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 输出契约 Schema |
| `scripts/plan_and_align_search.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 自动发现输入；生成多分面同义词/布尔矩阵（General/PubMed/EuropePMC）、跨库去重、冲突审计与确定性排序 |
| `scripts/build_search_output.py` | Python 3.9+ stdlib | 自动组装 `/app/output/result.json` 与报告，动态适配 `case.json` 的全部 `output_contract` 字段 |
| `scripts/validate_search_output.py` | Python 3.9+ stdlib | 非死锁诊断校验：仅对关键阻断项返回 `exit 1`，其余作为结构化 `warnings` 报告 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json` |
| `tests/test_search_skill.py` | Python 3.9+ stdlib | Harbor 合规、自动发现/缺 `case.json`、多分面布尔矩阵、动态契约及 12 项关键/建议校验单测 |

---

## 2. 快速调用步骤（支持自动路径发现）

```bash
# 1. 生成多分面同义词矩阵、跨库去重并排序候选文献（< 1s）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/plan_and_align_search.py \
  --out /app/work/search_analysis.json --md-out /app/work/search_report.md

# 2. 组装 /app/output/result.json 与报告（动态适配 output_contract）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_search_output.py \
  --out-dir /app/output

# 3. 运行非死锁诊断校验（critical_errors 为空即 exit 0）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_search_output.py \
  --out-dir /app/output --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 检索结果为空或接口限流/报错 | `results` 为空或含 `429`/`timeout`/`error` | 记入 `query_gaps` 与 `uncertainties`，生成多库布尔扩展建议（标注为未执行建议） |
| 跨库元数据冲突 | 同 `canonical_key` 年份或标题不一致 | 写入 `metadata_conflicts` 与 `uncertainties`，保留双方原始值与来源 |
| 缺失关键元数据 | `doi`/`year`/`authors` 为空 | 标注 `missing_fields`，降级采用标题-作者指纹对齐，严禁凭空补写 |
| 本地增量导入与主动检索混淆 | 存在 `incremental_import_states` | 在 `source_provenance` 中区分 `query_round` 与 `organizer_local_import` |
| 离线/有限语料无法覆盖全网 | 无实时远程检索响应 | 声明 `live_remote_coverage: "not_checked_offline"`，严禁声称全网查全 |
