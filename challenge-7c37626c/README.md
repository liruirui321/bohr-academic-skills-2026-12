# Formula Parser & Mathematical Reasoning Verifier (`challenge-7c37626c`, V2)

面向 **公式解析与数学推理（`challenge-7c37626c`）** 的 MathML/LaTeX 提取、`SymPy` 符号与量纲核验、变量来源绑定与安全 AST 数值复算 Skill。重点突出 **`/app/output/result.json`** 显式交付、兼容动态 `output_contract`、精确区分文内聚合指标与缺失公式分支，并采用防死锁校验消除无效重试。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步公式解析与推理协议、显式 `/app/output/result.json` 交付规范、防补零/防反推红线 |
| `README.md` | 无依赖 | 文件清单、CLI 命令、输出字段与异常处置表 |
| `references/mathml-and-verification-rules.md` | 无依赖 | MathML 转 LaTeX、SymPy 符号与 SI 量纲核验、变量来源分类及缺失分支策略 |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 输出 Schema |
| `scripts/parse_mathml_and_tex.py` | Python 3.9+（可选 `PyMuPDF`/`pdftotext`） | 自动发现输入目录（可无 `case.json`），解析 MathML/TeX/PDF/JSON，区分符号公式与文内聚合指标 |
| `scripts/verify_formula_math.py` | Python 3.9+（支持 `SymPy` + 安全 AST 兜底） | 执行 SymPy 符号等价性检查、SI 单位量纲一致性检查、安全数值代入（绝不填 0）并写出 `/app/output/result.json` |
| `scripts/validate_math_output.py` | Python 3.9+ stdlib | 防死锁验收器：仅在缺失/非法 `/app/output/result.json`、空交付、错误 `case_id`、占位符时 `exit 1`，其余检查输出 `warnings` 并 `exit 0` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 合成 MathML 提取与 SymPy/AST 核验示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `/app/output/result.json` |
| `tests/test_math_skill.py` | Python 3.9+ (`unittest`) | 单元测试（MathML、SymPy 等价性、量纲核验、缺失变量拒填 0、无 `case.json` 自动发现与防死锁负例）与 Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速开始（Quick Start）

```bash
# 1. 自动发现输入并提取 MathML / LaTeX 公式与上下文
python3 -B /skills/weekly-skill/scripts/parse_mathml_and_tex.py

# 2. 运行 SymPy 符号、SI 量纲与安全 AST 数值核验，并直接生成 /app/output/result.json
python3 -B /skills/weekly-skill/scripts/verify_formula_math.py \
  --extracted-json /app/work/formulas_extracted.json \
  --draft /app/work/math_draft.json \
  --out-dir /app/output

# 3. 运行防死锁最终校验（确认 /app/output/result.json 有效）
python3 -B /skills/weekly-skill/scripts/validate_math_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
