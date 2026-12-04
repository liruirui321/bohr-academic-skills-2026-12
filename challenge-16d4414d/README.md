# Paper Logic & Argumentation Review (`challenge-16d4414d`)

本 Skill 面向 **论文质量审查｜论文逻辑与论证审查（`challenge-16d4414d`）**，围绕“论点抽取—证据支撑—推理链—章节衔接—严重度与可执行建议”五大逻辑维度及题目要求的六大审查面，提供零外部依赖的句子级全文索引、归属防误判护栏与确定性审计闭环，产出逐句可回查的 `result.json`。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步逻辑与论证审查协议、句子级定位与防误读规则 |
| `README.md` | 无依赖 | 交付清单、CLI 用法与异常处理表 |
| `references/logic-argument-playbook.md` | 无依赖 | 五维逻辑审查矩阵、归属误读豁免规则、严重度依据与改写模板 |
| `references/config-schema.json` | 无依赖 | 全文分段、归属护栏与防截断配置 Schema |
| `references/output-schema.json` | 无依赖 | `result.json` 逻辑审查契约 Schema |
| `scripts/inspect_logic_argument_case.py` | Python 3.9+ 标准库（可选 `pdftotext`/`pdfinfo`） | 全文无截断分段分句索引（PDF/DOCX/TXT/MD/TEX/JSON），提取引言承诺、因果/相关性线索、他人观点/对照组/假设标记及跨节方向词 |
| `scripts/audit_logic_output.py` | Python 3.9+ 标准库 | 确定性审计：契约字段、六类通用面+五类逻辑维度覆盖、句子级定位粒度（拒绝仅给章节名）、逐字原文核验、他人观点/对照组防误判、严重度依据与可执行建议检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 完全合成的非泄题端到端操作示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成 `result.json` 输出样例 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 链接 |

---

## 2. 最小调用流程

```bash
# 1) 预检输入并构建句子级索引
python3 -B scripts/inspect_logic_argument_case.py \
  --case-json /input/case.json \
  --task-md /input/task.md \
  --out /app/work/inspection.json

# 2) Agent 按 SKILL.md 审查全篇并写入 /app/output/result.json

# 3) 运行确定性审计直至 exit 0
python3 -B scripts/audit_logic_output.py \
  --case-json /input/case.json \
  --inspection-json /app/work/inspection.json \
  --out-dir /app/output \
  --out /app/work/audit_report.json
```

---

## 3. 异常识别与恢复表

| 异常情形 | 预检/审计信号 | 规范处置方式 |
| --- | --- | --- |
| 仅定位到章节名未落到句子 | `SECTION_ONLY_LOCATOR` | 从 `source_index.json` 补齐 `paragraph`/`sentence` 编号与精确 `locator_string` |
| 把他人观点、对照组或假设误判为作者自相矛盾 | `ATTRIBUTED_OR_CONTROL_MISREAD` | 核实句子归属标签（`attributed_viewpoint` / `hypothetical_or_control`），删除误报或说明为何作者实际采信该表述 |
| 建议空洞不可执行（如“建议补充论证”） | `VAGUE_OR_EMPTY_RECOMMENDATION` | 写明修改哪一句、补充何种对照/证据或将因果表述降级为相关性表述 |
| 长文缺页或扫描件无法解析 | `scanned_pages` 非空或关键章节缺失 | 在 `uncertainties` 与 `unchecked_items` 写明未审章节/页码，`status.code` 设为 `partial` |
