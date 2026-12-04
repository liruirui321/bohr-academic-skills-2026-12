# Literature Quality Appraisal & Source-Bound Audit (`challenge-bace1c46`)

本 Skill 面向 **文献研究质量评价（`challenge-bace1c46`）**，提供基于本地授权语料（PDF、Crossref/EuropePMC/出版商响应、保留引文图与组织方增量导入状态）的检索筛选溯源与结构化文献质量评价流水线，严格落实 **维度—判断—证据—等级** 四元对齐与 **缺证据可弃权（`insufficient_evidence`）** 原则。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步文献质量评价与溯源防编造协议 |
| `README.md` | 无依赖 | 资源清单、快速调用、输入输出契约与异常处理表 |
| `references/quality-appraisal-playbook.md` | 无依赖 | 4 大评价维度、偏倚风险四档判据、等级汇总规则与人工复核裁决流程 |
| `references/appraisal-rubrics.json` | 无依赖 | 机器可读多研究类型量表映射、偏倚枚举与分级聚合阈值 |
| `references/config-schema.json` | 无依赖 | 评价配置 Schema（全文最小字符阈值、严格弃权开关、来源边界） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化评价表与逐字证据契约 Schema |
| `scripts/inventory_and_assess_corpus.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点本地 PDF/Crossref/EuropePMC/引文图/增量导入状态，判定每篇文献全文可得性并检测撤稿/预印本/元数据冲突 |
| `scripts/validate_quality_output.py` | Python 3.9+ stdlib | 10 项确定性校验：4 维度覆盖、等级可解释性、仅摘要禁编造全文判断、原文逐字溯源、禁用实时全网/新颖性空泛断言 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端质量评价示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_quality_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点语料来源、引文图与每篇文献全文可得性
python3 -B /skills/weekly-skill/scripts/inventory_and_assess_corpus.py \
  --input-dir /input \
  --out /app/work/quality_inventory.json \
  --md-out /app/work/quality_inventory.md

# 2. 按量表产出 /app/output/result.json（含维度-判断-证据-等级与筛选依据）

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_quality_output.py \
  --case-json /input/case.json \
  --inventory-json /app/work/quality_inventory.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 仅摘要或元数据可得（缺全文） | `text_availability in {"abstract_only", "metadata_only"}` | 依赖全文的维度强制置为 `insufficient_evidence`（弃权），禁止从摘要脑补随机化/盲法/统计细节 |
| 撤稿 / 预印本 / 版本冲突 | `is_retracted=true` 或 `is_preprint=true` 或跨源元数据不一致 | 在 `uncertainties` 单列警示并降级采信，提示人工核对正式出版版本 |
| 增量导入状态混入检索轮次 | 存在 `incremental_import_states` | 严格区分“本地增量导入”与“查询式检索命中”，不伪造远程在线检索覆盖率 |
| 等级标签孤立无汇总依据 | 缺失 `grade_rationale` 或维度覆盖 `< 4` 类 | 校验报错拦截，必须显式写出各维度结果如何汇总至总等级 |
| 引文片段无法回到原文 | `verbatim_excerpt` 未在输入文本出现 | 校验拒绝；仅保留逐字可定位的句子/表格/字段引文与 `locator` |
