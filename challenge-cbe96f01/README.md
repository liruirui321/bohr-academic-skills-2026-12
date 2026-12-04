# Citation & Fact Verification (`challenge-cbe96f01`, v2.0.0)

本 Skill 面向 **论文质量审查｜引用与事实核验（`challenge-cbe96f01`）**，围绕“引用是否支持结论、事实来源是否可靠、证据定位是否落回原文”构建 `< 2s` 确定性预检、引文-论断与数值交叉核对，以及零死锁后置审计闭环，输出 `/app/output/result.json` 与动态 `output_contract` 交付物。

---

## 1. V2 资源清单（v2.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步中英双语核验协议：自动发现、六维审查、四态引用对齐、动态契约交付 |
| `README.md` | 无依赖 | V2 资源清单、CLI 自动发现用法、异常处置表与自测说明 |
| `references/citation-verification-playbook.md` | 无依赖 | 引用支持四态矩阵、来源等级、六大审查面覆盖、严重度标定与非死锁审计说明 |
| `references/config-schema.json` | 无依赖 | 审查配置与边界策略 JSON Schema |
| `references/output-schema.json` | 无依赖 | `result.json` 审查输出契约 Schema |
| `scripts/inspect_citation_case.py` | Python 3.9+ 标准库（可选 `pdftotext` + `fitz`/PyMuPDF 兜底） | 自动发现 `/input` / `./input` / cwd（容忍缺失 `case.json`），行尾连字符清理，解析编号 `[k]` + 作者年份 `(Author, Year)` + `.bib` 条目，生成 `claim_citation_cross_check` 与 `numeric_cross_check_table` |
| `scripts/audit_citation_output.py` | Python 3.9+ 标准库 | 非死锁终检器：仅对缺失/非法 `result.json`、空交付、缺失/不匹配 `case_id`、`output_contract` 缺漏及未替换占位符报 `critical_errors`（exit 1）；其余定位/引文/格式诊断写入 `warnings[]`（exit 0） |
| `examples/synthetic_walkthrough.md` | 无依赖 | 明确标注为合成的非泄题端到端示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成 `result.json` 结构示例（仅作格式参考） |
| `tests/test_citation_skill.py` | Python 3.9+ 标准库（可选 `fitz` 生成临时 PDF） | 完整自测集：Harbor 合规、PDF/DOCX/BIB/TXT 引用与数值审计、缺失 `case.json` 容错、关键失败 exit 1、建议性告警 exit 0 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 链接 |

---

## 2. 最小调用流程（支持自动发现）

```bash
# 1) 确定性预检（自动搜索 /input, /app/input, ./input, cwd；缺失 case.json 不报错）
python3 -B scripts/inspect_citation_case.py

# 2) 按 SKILL.md 阅读 work/inspection.json 与 work/source_index.json，
#    完成 6 大审查面核验并写入 /app/output/result.json（或 ./output/result.json）及 output_contract 要求路径

# 3) 非死锁终检（默认读取 /app/output 或 ./output）
python3 -B scripts/audit_citation_output.py
```

也可显式传参覆盖：`--input-dir`, `--case-json`, `--task-md`, `--out`, `--out-dir`, `--inspection-json`, `--index-json`。

---

## 3. 异常识别与非死锁处置表

| 异常情形 | 预检/审计信号 | 规范处置方式 |
| --- | --- | --- |
| `case.json` 缺失或未指定 | `case_json_present == false` | 自动切换目录扫描模式并正常输出 `inspection.json`，不抛 traceback |
| 扫描版 PDF 或空文本页 | `scanned_pages` 非空或 `extraction_status == "scanned_or_empty"` | 将受影响页码写入 `uncertainties` 与 `unchecked_items`，`status.code` 设为 `partial` 或 `unable_to_determine` |
| 引文全文未提供/离线不可查 | `status_hint == "external_fulltext_missing"` | `citation_support_verdict = "unable_to_determine"` 且 `verification_status = "pending_review"` |
| 预印本或撤稿文献信号 | `source_reliability_cues` / `reliability_flags` | 核对正文是否当作已同行评审定论或未声明更正/撤稿，按实归类 `factual_error` 或 `insufficient_evidence` |
| 跨节样本量/统计数值冲突 | `numeric_cross_check_table.cross_section_summary` | 同时摘录两处原文定位与原话，给出核对依据并建议作者统一口径 |
| 终检返回 `exit 1` vs `exit 0` | `critical_errors` 非空 vs 仅 `warnings` 非空 | 仅 `critical_errors`（缺文件/空交付/`case_id`错/占位符）触发 exit 1；`warnings` 作质量提示，避免无意义重试死循环 |

---

## 4. 本地测试

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_citation_skill.py
```
