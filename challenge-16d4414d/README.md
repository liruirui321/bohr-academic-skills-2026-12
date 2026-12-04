# Paper Logic & Argumentation Review (`challenge-16d4414d`)

本 Skill (`v2.0.0`) 面向 **论文质量审查｜论文逻辑与论证审查（`challenge-16d4414d`）**，围绕“论点抽取—证据支撑—推理链—章节衔接—严重度与可执行建议”五大逻辑维度及题目要求的六大审查面，提供零强制外部依赖的句子级全文索引（支持 PyMuPDF/`pdftotext` 双后端与断词连字符清理）、跨章节矛盾与承诺-交付预分析、归属防误判护栏与非阻塞确定性审计闭环。

---

## 1. 资源清单（v2.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步中英双语逻辑与论证审查协议、句子级定位、防误读与动态契约规则 |
| `README.md` | 无依赖 | 交付清单、CLI 自动发现用法与异常处理表 |
| `references/logic-argument-playbook.md` | 无依赖 | 五维逻辑审查矩阵、归属误读豁免规则、严重度依据与改写模板 |
| `references/config-schema.json` | 无依赖 | 全文分段、归属护栏与防截断配置 Schema |
| `references/output-schema.json` | 无依赖 | `result.json` 逻辑审查契约 Schema |
| `scripts/inspect_logic_argument_case.py` | Python 3.9+ 标准库（支持 `pdftotext`/`pdfinfo` 与可选 `fitz`/PyMuPDF 回退） | 全文无截断分段分句索引（PDF/DOCX/TXT/MD/TEX/JSON），支持自动路径发现与缺省 `case.json` 容错、断词连字符修复、承诺-交付预分析（`unfulfilled_promises_candidates`）、跨章节数值/极性差异检测（`cross_section_numeric_and_polarity_diffs`）及扩展归属/对照/局限/反事实护栏（`expanded_attribution_control_guards`） |
| `scripts/audit_logic_output.py` | Python 3.9+ 标准库 | 非阻塞确定性审计：`critical_errors`（exit 1）仅拦截缺失/非法 `result.json`、空交付或缺失 `output_contract` 必需文件、`case_id` 不匹配与未替换占位符；样式/定位/引用/归属规则均作为非阻塞 `warnings[]`（exit 0）输出 |
| `tests/test_logic_skill.py` | Python 3.9+（合成测试可选 `fitz`） | Harbor 合规性、PDF 断词修复、DOCX/TXT 索引、跨章节预检、归属护栏、缺省 `case.json` 容错、关键失败（exit 1）与建议性警告（exit 0）测试集 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 完全合成的非泄题端到端操作示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成 `result.json` 输出样例 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 链接 |

---

## 2. 最小调用流程（支持自动路径发现）

```bash
# 1) 预检输入并构建句子级索引（自动搜索 /input, /app/input, ./input, cwd；容错缺省 case.json）
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/inspect_logic_argument_case.py \
  --out ./work/inspection.json

# 2) Agent 按 SKILL.md 审查全篇并写入 /app/output/result.json（或 ./output/result.json）及 output_contract 声明文件

# 3) 运行非阻塞确定性审计（critical_errors 为空即 exit 0，建议性问题写入 warnings[]）
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/audit_logic_output.py \
  --inspection-json ./work/inspection.json \
  --out-dir ./output \
  --out ./work/audit_report.json
```

运行内置测试集：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_logic_skill.py
```

---

## 3. 异常识别与恢复表

| 异常情形 | 预检/审计信号 | 规范处置方式 |
| --- | --- | --- |
| `result.json` 缺失、JSON 损坏或 `result` 为空 | `MISSING_RESULT_JSON` / `EMPTY_RESULT_DELIVERABLE` (exit 1) | 补写有效 `/app/output/result.json` 与 `output_contract` 声明的必需文件 |
| 存在未替换占位符（`TODO`/`TBD`/`[insert...]`） | `UNREPLACED_PLACEHOLDER` (exit 1) | 用真实原文证据与可执行修改意见替换占位符 |
| 仅定位到章节名或引用片段与原文不一致 | `warnings[]`: `SECTION_ONLY_LOCATOR` / `QUOTE_NOT_FOUND_IN_SOURCE` (exit 0) | 从 `source_index.json` 补齐 `paragraph`/`sentence` 与逐字 `source_quote` |
| 把他人观点、对照组、局限性或反事实假设误判为作者自相矛盾 | `warnings[]`: `ATTRIBUTED_OR_CONTROL_MISREAD` (exit 0) | 核实 `expanded_attribution_control_guards` 与 `claim_attribution`，移除误报 |
| 长文缺页或扫描件无法解析 | `has_incomplete_extraction: true` (`scanned_pages` 非空) | 在 `uncertainties` 与 `unchecked_items` 写明未审章节/页码，`status.code` 设为 `partial` |
| 缺少 `case.json` | `case_json_status: "missing"` | 自动基于发现的稿件文件完成索引与审计，不报错中断 |
