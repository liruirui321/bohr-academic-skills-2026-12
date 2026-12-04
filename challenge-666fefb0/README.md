# Literature & Material Auto-Classifier (`challenge-666fefb0`)

本 Skill 面向 **科研资料管理｜文献与资料自动分类（`challenge-666fefb0`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的层级自动分类、受控同义词归并标签生成（防标签爆炸）、带字段缺失降级的确定性自动命名、基于内容哈希与版本注记的预印本/正式版/补充材料区分、可回滚批量落库与 10 项输出校验流程。重点杜绝四类典型失效：**只给建议不落库、缺元数据时凭空猜作者年份、命名/去重覆盖破坏版本、无控同义标签爆炸**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步文献与资料自动分类、标签控制、自动命名与幂等批量整理协议 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/classification-playbook.md` | 无依赖 | 分类层级规范、跨主题边界规则、同义标签归一、降级命名模板与版本保留优先级 |
| `references/controlled-tag-vocab.json` | 无依赖 | 机器可读受控词表、同义词映射表、文献类型枚举与标签上限配置 |
| `references/config-schema.json` | 无依赖 | 自动分类器配置 Schema（命名模板、单篇最大标签数、哈希校验开关） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 分类清单、受控标签、版本组、操作日志与回滚 Schema |
| `scripts/classify_and_organize.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input`、正文/元数据分类、受控标签抽取、去重与版本区分、安全落库及回滚生成 |
| `scripts/validate_classification_output.py` | Python 3.9+ stdlib | 10 项确定性校验：文件数守恒、分类依据完整、防标签爆炸、零覆盖冲突、哈希与回滚完备、逐字证据回溯 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_classification_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入批次、执行自动分类/标签归一/版本区分并安全落库
python3 -B /skills/weekly-skill/scripts/classify_and_organize.py \
  --input-dir /input \
  --materialize-dir /app/work/classified_library \
  --out /app/work/classification_analysis.json \
  --md-out /app/work/classification_report.md

# 2. 基于 classification_analysis.json 核验分类依据与逐字证据，写入 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_classification_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/classification_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 跨主题文献（同时命中多个类目） | `matched_categories` 数量 >= 2 | 按确定性规则择一为主目录 `primary_category`，其余写入 `secondary_categories`，不重复复制文件 |
| 缺失作者或年份的自动命名降级 | `authors` 或 `year` 为 `null` | 降级为 `{DocType}-{YearOrUndated}-{CleanStem}`，严禁凭空补造作者或年份 |
| 预印本与正式版或补充材料并存 | `version_role` 分别为 `preprint`/`published`/`supplementary` | 保留各自独立文件与版本关联组 `version_groups`，正式版为主版本、预印本归档保留 |
| 空文件、加密/无文本层 PDF 或损坏文件 | `size_bytes == 0`、`pdftotext` 空输出或解析报错 | 写入 `unhandled_or_anomalous_files` 与 `uncertainties`，不静默跳过 |
| 命名清洗后出现重名冲突 | 目标路径 `target_rel_path` 冲突 | 自动追加 8 位短哈希后缀消歧并在 `operations_log` 与 `rollback_plan` 留痕 |
