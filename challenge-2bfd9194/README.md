# Research Library & File Manager (`challenge-2bfd9194`)

本 Skill 面向 **科研资料管理｜科研资料库与文件管理（`challenge-2bfd9194`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的科研文件全量盘点与 SHA-256 校验、基于内容哈希的别名去重、版本链重建、带字段出处的元数据维护、无覆盖安全落库与可回滚操作日志，以及 10 项确定性输出校验流程。重点杜绝四类典型失效：**只提建议不落库、静默跳过异常/无权限/损坏文件、同名覆盖破坏版本链、无出处凭空猜测元数据**。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步科研资料库修复与文件管理协议及红线约束 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/library-management-playbook.md` | 无依赖 | 内容哈希去重、版本链重建、元数据出处规范与零覆盖回滚策略 |
| `references/library-policy.json` | 无依赖 | 机器可读目录层级模板、文件类型规则与异常状态码 |
| `references/config-schema.json` | 无依赖 | 资料库管理器配置 Schema（哈希算法、文件名清洗规则、字符上限） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化清单、版本链、操作日志与回滚 Schema |
| `scripts/manage_research_library.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 全量盘点 `/input`、计算 SHA-256、识别重复与版本链、安全落库并生成回滚与检索索引 |
| `scripts/validate_library_output.py` | Python 3.9+ stdlib | 10 项确定性校验：文件数守恒、目标路径零冲突、哈希一致、出处完整、回滚完备、逐字证据回溯 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_library_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入文件与版本备注、计算哈希去重、安全落库并生成索引与回滚计划
# （省略 --input-dir / --case-json 时自动按 [explicit, case_json.parent, /input, /app/input, ./input, ./materials, .] 探测，并跳过空/仅含隐藏文件目录）
python3 -B /skills/weekly-skill/scripts/manage_research_library.py \
  --materialize-dir /app/work/organized_library \
  --out /app/work/library_analysis.json \
  --md-out /app/work/library_report.md

# 2. 基于 library_analysis.json 组装 /app/output/result.json（含完整证据与不确定性）

# 3. 运行确定性输出校验（exit 0 通过；支持自动探测 case.json 与 out_dir）
python3 -B /skills/weekly-skill/scripts/validate_library_output.py \
  --analysis-json /app/work/library_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 相同内容不同文件名/别名 | `sha256` 完全一致但路径不同 | 归入 `exact_hash_duplicates`，主文件入库、别名归档并保留原路径映射，严禁静默删除 |
| 同名不同版本或修订版 | 文件名/版本注记含 `v1`/`v2`/`draft`/`final` 且 `sha256` 不同 | 重建 `version_chains`，按规范后缀区分版本落库，禁止后者覆盖前者 |
| 空文件、损坏文件或无文本层扫描 PDF | `size_bytes == 0`、`pdftotext` 输出为空或读取异常 | 记入 `skipped_or_anomalous_files` 与 `uncertainties`，不标为“全部成功” |
| 关键元数据缺失（无作者/年份/DOI） | 伴随表与正文中均无对应字段 | 字段保留 `null` 并写入 `missing_metadata_fields`，严禁根据文件名猜测 |
| 目标文件名冲突或超长中文/特殊字符 | 清洗后 `target_path` 重复或含非法路径字符 | 自动追加短哈希或序号消歧，并在 `operations_log` 与 `rollback_plan` 留痕 |
