# LaTeX Writing & Compilation (`product-arena-07-865de7e4`)

本 Skill 面向 **写作13｜LaTeX 写作与编译（`product-arena-07-865de7e4`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多文件 LaTeX 工程扫描、`.log`/`.blg` 全量根因定位、宏包加载顺序与交叉引用静态检查、多轮编译闭环及可重复构建清单生成流程，围绕 **编译得通、改得对、交得可用、复现得了** 四大目标设计。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步 LaTeX 诊断、修复、多轮编译与可重复交付协议 |
| `README.md` | 无依赖 | 资源清单、快速调用步骤、异常恢复表 |
| `references/latex-playbook.md` | 无依赖 | 宏包顺序、数学公式、三线表浮动体、交叉引用与复现配方规范 |
| `references/error-taxonomy.json` | 无依赖 | 机器可读 LaTeX 错误分类与宏包加载顺序规则 |
| `references/config-schema.json` | 无依赖 | 编译器选择、编译轮次与防伪造编译成功配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化输出契约 Schema |
| `scripts/audit_and_compile_latex.py` | Python 3.9+ stdlib（自动探测 `pdflatex`/`xelatex`/`lualatex`/`bibtex`/`biber`） | 扫描 `.tex`/`.bib`/`.log`，检测括号/环境失配、宏包顺序冲突、悬空 `\ref`/`\cite` 并执行多轮编译 |
| `scripts/validate_latex_output.py` | Python 3.9+ stdlib | 10 项确定性校验：禁止伪造 `compile_passed`、可编辑 `.tex` 语法平衡、根因诊断齐全、复现配方完整 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端使用示例（非正式案例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明） |
| `tests/test_latex_skill.py` | Python 3.9+ stdlib | 单元测试 + 11 项负向完整性测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 静态审计工程结构、宏包顺序、交叉引用并解析已有 .log 全量错误
python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /input \
  --out /app/work/latex_audit.json

# 2. 修复源码后运行多轮编译（若环境装有 TeX 发行版）
python3 -B /skills/weekly-skill/scripts/audit_and_compile_latex.py \
  --input-dir /app/work/fixed_src \
  --compile \
  --work-dir /app/work \
  --out /app/work/latex_compile_audit.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_latex_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/latex_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 宏包加载顺序冲突（如 `cleveref` 早于 `hyperref`） | `package_load_order_conflict` | 调整导言区顺序，确保 `hyperref` 在绝大多数宏包之后且在 `cleveref` 之前 |
| 编译报错级联导致只看第一条错 | `.log` 含多处 `! ...` / `l.<line>` | `parse_tex_log` 逐条提取全部错误与文件行号，避免漏修后续错误 |
| 缺少 TeX 编译器或缺失 `.cls`/字体 | `tools_available` 为空或 `compiler_unavailable` | 如实报告 `compiler_status: "compiler_unavailable"` 与静态校验结果，严禁伪造 `compile_passed: true` |
| 交付源码括号或环境未闭合 | `tex_is_balanced` 返回 `False` | 校验脚本直接拦截报错，定位未闭合 `{` 或 `\begin{...}` 行号 |
