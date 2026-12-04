# Cross-Language Literature Search & View Alignment (`challenge-802a7115`)

本 Skill 面向 **科研检索｜跨语言文献检索（`challenge-802a7115`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多语种题录盘点、可控术语表与回译风险核验、原文/译文/仅英文摘要/完全重复视图识别、作品级去重归并及逐字证据溯源工具链，严防“机翻错配、仅凭英文摘要冒充全文、译文与重复版虚增研究计数、编造未见语种或实时在线覆盖”。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步跨语言文献检索、视图分层归并与防编造协议 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常处置表 |
| `references/crosslingual-playbook.md` | 无依赖 | 术语对齐、回译复核、语种与版本判定、Work/View 去重细则 |
| `references/view-taxonomy.json` | 无依赖 | 机器可读视图类型、语种脚本规则与错配风险分类表 |
| `references/config-schema.json` | 无依赖 | 分析器配置 Schema（标题相似度阈值、目标语种清单、回译风险开关） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 跨语言检索结果与视图归并 Schema |
| `scripts/analyze_crosslingual.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 多语种记录、识别脚本与 `body_language`、划分视图类型并去重归并至 `canonical_works` |
| `scripts/validate_crosslingual_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：Work/View 计数守恒、归属元数据完整、仅摘要边界、逐字证据接地、防实时/未见语种宣称 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题双语检索端到端说明 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式示意，非正式案例答案） |
| `tests/test_crosslingual_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点 /input 多语种文献视图、识别原文/译文/摘要版/重复版并归并至作品级
python3 -B /skills/weekly-skill/scripts/analyze_crosslingual.py \
  --input-dir /input \
  --out /app/work/crosslingual_analysis.json \
  --md-out /app/work/crosslingual_report.md

# 2. 基于 crosslingual_analysis.json 完成双向查询、术语对齐与证据整理，写入 /app/output/result.json

# 3. 运行 10 项确定性校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_crosslingual_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/crosslingual_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 仅有英文摘要，正文为非英语或缺失 | `view_type == "english_abstract_only"` 或 `full_body_accessible == false` | 仅可引用摘要中实际出现的陈述，禁止宣称已核验正文实验细节，并在 `uncertainties` 标注 |
| 出版商译本与原语言正文并存 | 共享 `work_id`/`translation_of` 或同源 DOI 链接 | 合并到同一 `canonical_work_id`，保留两个视图的 `body_language` 与 `source`，研究数计为 1 |
| 跨库完全重复记录 | 同 DOI / 同规范化标题且 `view_type == "exact_duplicate"` | 计入 `exact_duplicate_count`，不得计入 `unique_work_count` |
| 术语存在字面误译或假朋友词风险 | `false_friend_risk == "high"` 或回译偏离原学科概念 | 标记 `mistranslation_risk_flagged`，改用学科受控术语并记录核对依据 |
| 离线快照无实时检索或存在未见语种 | 本地文件快照无实时 API 响应 | 诚实输出 `live_remote_coverage: "not_checked_offline"`，严禁宣称覆盖未见语种或新增未见研究 |
