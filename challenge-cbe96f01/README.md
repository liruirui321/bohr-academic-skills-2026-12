# Citation & Fact Verification (`challenge-cbe96f01`)

本 Skill 面向 **论文质量审查｜引用与事实核验（`challenge-cbe96f01`）**，围绕“引用是否支持结论、事实来源是否可靠、证据定位是否落回原文”构建零外部依赖的确定性预检与核验闭环，输出可复核的 `result.json`（含 `case_id`, `result`, `evidence`, `status`, `uncertainties`, `changes` 及 `output_contract` 全字段）与可读审查报告。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步引用与事实核验工作流、四态支持判定与防编造红线 |
| `README.md` | 无依赖 | 交付清单、CLI 用法、输入输出说明与异常处理表 |
| `references/citation-verification-playbook.md` | 无依赖 | 引用支持四态矩阵、来源等级、六类审查面覆盖与严重度标定规范 |
| `references/config-schema.json` | 无依赖 | 审查配置与边界策略 JSON Schema |
| `references/output-schema.json` | 无依赖 | `result.json` 审查输出契约 Schema |
| `scripts/inspect_citation_case.py` | Python 3.9+ 标准库（可选 `pdftotext`/`pdfinfo`） | 解析 `/input/` 全量材料（PDF/DOCX/TXT/MD/BIB/TEX/JSON），建立带页/节/段定位串的 `source_index.json`，自动筛查孤儿引文、年份错配、预印本/撤稿信号、跨节数值差异与学术规范声明 |
| `scripts/audit_citation_output.py` | Python 3.9+ 标准库 | 确定性后置审计：校验契约字段、`case_id`、六大审查面覆盖、逐字引文落地（防幻觉编造）、页码边界、引文与数值保真、四态/待复核逻辑与可执行建议 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 完全合成的非泄题端到端复现示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 符合契约的合成 `result.json` 示例（仅作格式示意） |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 链接 |

---

## 2. 最小调用流程

```bash
# 1) 预检输入并建立原文定位索引
python3 -B scripts/inspect_citation_case.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json

# 2) Agent 按 SKILL.md 完成审查并写入 /app/output/result.json

# 3) 运行确定性审计直至 exit 0
python3 -B scripts/audit_citation_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```

---

## 3. 异常识别与恢复表

| 异常情形 | 预检/审计信号 | 规范处置方式 |
| --- | --- | --- |
| 扫描版 PDF 或空文本页 | `scanned_pages` 非空或 `extraction_status == "scanned_or_empty"` | 将受影响页码写入 `uncertainties` 与 `unchecked_items`，`status.code` 设为 `partial` 或 `unable_to_determine`，严禁凭标签猜内容 |
| 引文全文未提供/离线不可查 | `citation_support_verdict == "unable_to_determine"` | 设 `verification_status = "pending_review"`（待复核），列入 `pending_review_items`，不伪造支持/反对结论 |
| 预印本或撤稿文献信号 | `source_reliability_cues` 命中 `bioRxiv`/`medRxiv`/`RETRACTED` | 核对正文是否当作已同行评审定论或未声明更正/撤稿，按实归类 `factual_error` 或 `insufficient_evidence` |
| 摘要/正文/表格数字打架 | `numeric_mentions_by_section` 跨节数值不一致 | 同时摘录两处原文定位与原话，给出核对依据并建议作者统一口径 |
| 输出引文编造或页码越界 | `audit_citation_output.py` 返回 exit 1（`QUOTE_NOT_FOUND` / `PAGE_OUT_OF_RANGE`） | 回查 `source_index.json` 替换为逐字原文与真实页码，重新审计至 exit 0 |
