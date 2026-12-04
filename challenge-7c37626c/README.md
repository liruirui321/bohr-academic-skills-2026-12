# Formula Parser & Mathematical Reasoning Verifier (`challenge-7c37626c`)

本 Skill 面向 **公式解析与数学推理（`challenge-7c37626c`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的出版商 XML/MathML 公式无损还原、逐符号原文定义溯源、推导前提与边界拆解、安全 AST 数值代入复算与缺失分支诚实上报流水线。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步公式识别、变量溯源、推导拆解与防反推/防填零规范 |
| `README.md` | 无依赖 | 文件清单、CLI 命令、输出结构与异常处置表 |
| `references/math-output-schema.json` | 无依赖 | `/app/output/result.json` 数学解析与核验输出 Schema |
| `references/mathml-and-verification-rules.md` | 无依赖 | MathML->LaTeX 映射规则、变量定义来源分级与缺失分支处置规范 |
| `scripts/parse_mathml_and_tex.py` | Python 3.9+ stdlib（可选探测 `pdftotext`） | 解析 `publisher-source.xml` / `source-formulas.xml` 中的 `<mml:math>` 树（保留分式、上下标、矩阵与公式 ID）及文本/PDF 公式，识别缺失公式分支 |
| `scripts/verify_formula_math.py` | Python 3.9+ stdlib (`ast`, `math`) | 检查 LaTeX 括号配对、变量表覆盖率与基于 AST 的安全数值代入/数量级核验（无 `eval()`），缺失操作数时拒绝填 `0` |
| `scripts/validate_math_output.py` | Python 3.9+ stdlib | 12 项确定性验收校验：契约字段、括号完整性、符号溯源、`missing_math_branch` 诚实门槛与防占位符检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端示例说明（含正常复算与缺失分支两类示范） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（非正式案例结果） |
| `tests/test_math_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试与负例回归测试 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 解析 MathML / XML / PDF / 文本中的公式与上下文定义
python3 -B /skills/weekly-skill/scripts/parse_mathml_and_tex.py \
  --input-dir /input \
  --out /app/work/formulas_extracted.json \
  --md-out /app/work/formulas_extracted.md

# 2. 运行 AST 安全数学核验并构建 /app/output/result.json（可传入 --draft /app/work/math_draft.json）
python3 -B /skills/weekly-skill/scripts/verify_formula_math.py \
  --case-json /input/case.json \
  --extracted-json /app/work/formulas_extracted.json \
  --out-dir /app/output

# 3. 运行 12 项确定性校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_math_output.py \
  --case-json /input/case.json \
  --extracted-json /app/work/formulas_extracted.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 快照缺失公式或可复算原始数据 | 无 `source-formulas.xml` 且正文未含公式/逐条预测数据（`missing_math_branch: true`） | 核对已有明确指标与条件；需缺失对象的推导/复算报告 `status: "partial"` 或 `"cannot_determine"`，严禁反推公式或把未知填 `0` |
| 符号未在原文定义 | 公式符号在 `variable_table` 中无原文定义段落 | 标为 `definition_source: "unreported"` 并记入 `uncertainties[]`，不混作作者显式定义 |
| 单位缺失或量纲冲突 | 数值代入存在 `mm` vs `m` 或无单位 | 在 `numerical_checks[]` 明确标出 `unit_mismatch` 或 `unit_unreported` |
| 复杂 MathML / 括号不配对 | `<mfrac>`/`<msubsup>` 转换后括号失衡 | 保留原始 MathML XML 片段与 `formula_id` 并报告校验错误以修复 |
| 扫描件无文本层 / 公式图像模糊 | 页面无法提取文本 | 标记 `status: "unreadable"` 与需人工核验页码 |
