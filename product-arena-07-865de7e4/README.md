# LaTeX Writing & Compilation (`product-arena-07-865de7e4`, V2)

本 Skill 面向 **写作13｜LaTeX 写作与编译（`product-arena-07-865de7e4`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的自动路径发现、多文件 LaTeX 工程扫描、`.log`/`.blg` 全量根因解析、数学/表格/图形路径/宏包顺序检查、多轮 `pdflatex`/`xelatex`/`bibtex`/`biber` 编译闭环，以及动态匹配 `output_contract` 的 `/app/output/result.json` 生成与零死锁校验。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步双语 LaTeX 诊断、修复、多轮编译与可重复交付协议 |
| `README.md` | 无依赖 | 资源清单、快速调用步骤、异常恢复表 |
| `references/latex-playbook.md` | 无依赖 | 宏包顺序、数学公式、三线表浮动体、交叉引用与复现配方规范 |
| `references/error-taxonomy.json` | 无依赖 | 机器可读 LaTeX 错误分类与宏包加载顺序规则 |
| `references/config-schema.json` | 无依赖 | 编译器选择、编译轮次与防伪造编译成功配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化输出契约 Schema |
| `scripts/audit_and_compile_latex.py` | Python 3.9+ stdlib（自动探测 `pdflatex`/`xelatex`/`lualatex`/`bibtex`/`biber`/`pdftoppm`） | 自动发现 `/input` / `./input` / `.`，解析 `.tex`/`.bib`/`.log`/`.blg`，检测括号/数学/宏包顺序/图形路径/交叉引用并执行多轮编译与 `--emit-result` |
| `scripts/validate_latex_output.py` | Python 3.9+ stdlib | 零死锁校验器：仅在缺失/非法 `result.json`、`case_id` 错配、空交付、缺失必填合同文件或占位符时 `exit 1`，其余转为 `warnings` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端使用示例（非正式案例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明） |
| `tests/test_latex_skill.py` | Python 3.9+ stdlib | 单元测试 + 真实多轮编译测试 + 致命/警告双轨负向测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 静态审计工程结构、数学定界符、图形路径、宏包顺序、交叉引用与 .log/.blg
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --out /app/work/latex_audit.json

# 2. 修复源码后运行多轮编译并生成符合 output_contract 的 /app/output/result.json
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /app/work/fixed_src \
  --compile \
  --work-dir /app/work \
  --out /app/work/latex_compile_audit.json \
  --emit-result \
  --out-dir /app/output

# 3. 运行零死锁输出校验（exit 0 通过）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_latex_output.py \
  --audit-json /app/work/latex_compile_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 宏包加载顺序冲突（如 `cleveref` 早于 `hyperref`） | `package_load_order_conflict` | 调整导言区顺序，确保 `hyperref` 在绝大多数宏包之后且在 `cleveref` 之前 |
| 数学定界符或环境未闭合 | `math_mode_error` / `brace_or_environment_mismatch` | 定位具体文件与行号，替换 `$$...$$` 为 `\[...\]` 或 `align` 并补全闭合 |
| 编译报错级联导致只看第一条错 | `.log`/`.blg` 含多处错误 | `parse_tex_log` 与 `parse_blg_log` 逐条提取全部错误与行号，避免漏修后续错误 |
| 缺少 TeX 编译器或缺失 `.cls`/字体 | `compiler_unavailable` 或 `tools_available` 为空 | 如实报告 `compiler_status` 与 `uncertainties[]`，严禁伪造 `compile_passed: true` |
