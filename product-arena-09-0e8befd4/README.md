# Scientific Nanopublication Builder & Linter (`product-arena-09-0e8befd4`, Reading 14)

本 Skill 面向 **阅读14｜Nanopublication（`product-arena-09-0e8befd4`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的科研断言原子化拆解、最小充分证据绑定、完整来源链建档、质量审计与机器可读 JSON / JSON-LD 导出流水线。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步 Nanopublication 拆解、证据绑定与质量校验规范 |
| `README.md` | 无依赖 | 文件清单、CLI 命令、输出结构与异常处置表 |
| `references/nanopub-schema.json` | 无依赖 | `/app/output/result.json` Nanopublication 输出 Schema |
| `references/atomicity-and-controlled-predicates.md` | 无依赖 | 原子断言拆分判据、最小证据判据、受控谓词词表与去重冲突规则 |
| `scripts/inspect_nanopub_source.py` | Python 3.9+ stdlib（可选探测 `pdftotext`） | 提取文献元信息、段落与句子索引及精确位置锚点 |
| `scripts/build_and_lint_nanopub.py` | Python 3.9+ stdlib | 拆解原子断言、执行粒度与证据质量审计、去重/冲突检测并导出 `result.json` + `nanopubs.jsonld` |
| `scripts/validate_nanopub_output.py` | Python 3.9+ stdlib | 12 项确定性验收校验：原子性粒度检查、四图结构完整性、受控谓词、逐字最小证据回溯与防占位符检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端示例说明 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（含被拆分/标记的质量审计样例） |
| `tests/test_nanopub_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试与负例回归测试 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 提取原文元数据与句子级定位索引
python3 -B /skills/weekly-skill/scripts/inspect_nanopub_source.py \
  --input-dir /input \
  --out /app/work/source_index.json \
  --md-out /app/work/source_index.md

# 2. 拆解原子断言、绑定最小证据并导出 JSON / JSON-LD
python3 -B /skills/weekly-skill/scripts/build_and_lint_nanopub.py \
  --case-json /input/case.json \
  --source-json /app/work/source_index.json \
  --out-dir /app/output

# 3. 运行 12 项确定性质量校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_nanopub_output.py \
  --case-json /input/case.json \
  --source-json /app/work/source_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 复合长句未拆分 | 断言包含多个分号/`and`/`whereas` 连接的独立命题 | Linter 标记 `compound_assertion_detected` 并拆分为独立原子断言 |
| 证据跨图表或仅图题 | 正文未给出支撑数值，仅引用 `Fig. N` 图像 | 将 `evidence_type` 标为 `unverified`/`indirect_inference` 并写入 `uncertainties[]` |
| 断言与证据冲突 | 主体/客体方向反转或数值不匹配 | 记入 `quality_audit.contradictions` 并降级或拒绝导出为已确认断言 |
| 原文缺少作者/年份/DOI | 输入元数据未提供相关字段 | 如实标记 `"unreported"` 并记入 `missing_provenance_flags`，严禁猜测补全 |
| 扫描件无文本层 / 加密 | 提取文本为空或检测到加密标记 | 标记 `status: "unreadable"` 与需人工/OCR 接管页码 |
