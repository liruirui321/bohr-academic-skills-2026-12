# LaTeX Writing & Compilation (`product-arena-07-865de7e4`, V2.1)

本 Skill 面向 **写作13｜LaTeX 写作与编译（`product-arena-07-865de7e4`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的自动路径发现（`/input`、`/app/input`、`./input`、`./materials`、`.`）、多文件 `\input`/`\include` 工程图扫描、静态深度诊断 + `.log`/`.blg` 根因解析、多轮 `pdflatex`/`xelatex`/`bibtex`/`biber` 编译闭环，以及动态匹配 `output_contract` 的 `result.json` 交付与零死锁校验。

---

## 1. 范围与关键质量提升（v2.1.0）

- **无 TeX 二进制时的纯标准库降级**：当运行环境缺少 `pdflatex`/`xelatex`/`bibtex`/`biber` 时，仍可依靠纯 Python 3.9+ 标准库完成全量静态根因审计、多文件图构建、括号/数学/表格检查与 `reproducible_build_recipe` 输出，并诚实标示 `compiler_status="compiler_unavailable"` 与 `status="partial"`。
- **深度静态诊断**：
  - 精确识别 BibTeX `@comment`/`@preamble`/`@string`，杜绝将注释内幽灵条目计入 `defined_bib_keys_count`。
  - 精准计算 `tabular`/`tabularx`/`longtable` 列数（含 `p{2cm}`、`*{n}{spec}`、`>{...}` 与 `\multicolumn`），定位行对齐错误。
  - 识别正文裸 `_`、`&` 与截断行末的未转义 `%`，检测重复 `\label`、宏包顺序冲突（`cleveref` 早于 `hyperref`、`natbib`+`biblatex`）及缺失 `\input`/插图。
- **紧凑可维护交付**：脚本总量压缩至 `860L`（`< 900L`），消除未请求的 `.png`/`.tar.gz` 副产物，在 Clean 与 Trap 用例上保持对称顶层 JSON 键。

---

## 2. 资源清单

| 路径 | 职责说明 |
| --- | --- |
| `SKILL.md` | 4 步 LaTeX 诊断、修复、多轮编译与可重复交付协议 |
| `README.md` | 范围、stdlib 降级说明、复现命令与质量改进概览 |
| `references/latex-playbook.md` | 宏包顺序、数学公式、三线表浮动体、交叉引用与复现配方规范 |
| `references/error-taxonomy.json` | LaTeX 错误分类与宏包加载顺序规则 |
| `references/config-schema.json` | 编译器与防伪造编译成功配置 Schema |
| `references/output-schema.json` | `result.json` 结构化输出契约 Schema |
| `scripts/audit_and_compile_latex.py` | 自动发现输入、静态根因审计、多轮编译与 `--emit-result` 交付 |
| `scripts/validate_latex_output.py` | 零死锁校验器（仅在缺失/错配/空交付/占位符时 `exit 1`） |
| `tests/test_latex_skill.py` | 单元测试、多轮编译测试、领域边界测试、双轨负向测试与 Harbor 检查 |

---

## 3. 复现命令

```bash
# 1. 静态审计工程（省略 --input-dir / --case-json 时自动发现 /input, /app/input, ./input, .）
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/audit_and_compile_latex.py --out work/latex_audit.json

# 2. 多轮编译并生成符合 output_contract 的交付物
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/audit_and_compile_latex.py \
  --input-dir work/fixed_src --compile --work-dir work \
  --out work/latex_compile_audit.json --emit-result --out-dir output

# 3. 运行零死锁输出校验与完整测试套件
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_latex_output.py \
  --audit-json work/latex_compile_audit.json --out-dir output --out work/validation_report.json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q
```
