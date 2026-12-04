# Scientific Data Visualizer (`challenge-9562cc8d`)

本 Skill 面向 **科研数据可视化（`challenge-9562cc8d`）**，提供从原始数据表 / SQLite 数据库与数据字典盘点、统计前提核对、图表选型与反模式拦截、色盲友好与期刊栏宽编码、矢量与 `>=300 dpi` 位图导出到“图-数逐元素一致性校验”的全链路可复现流程。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步科研数据可视化规范协议与防失真/防不可复现红线 |
| `README.md` | 无依赖 | 资源清单、快速调用、输入输出契约与异常处理表 |
| `references/viz-selection-playbook.md` | 无依赖 | 图型选择矩阵、反模式拒选规则、坐标轴/误差线/图注规范 |
| `references/palette-and-journal-specs.json` | 无依赖 | Okabe-Ito / NPG Nature 色盲友好色板、期刊栏宽/字号/DPI 规范 |
| `references/config-schema.json` | 无依赖 | 分析与审计配置 Schema（DPI 下限、色板、小样本阈值、最大类别数） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 与可视化复现证据输出契约 Schema |
| `scripts/inspect_and_profile_viz.py` | Python 3.9+ stdlib（`sqlite3`/`csv`/`json`） | 盘点 CSV/TSV/JSON/SQLite 表结构、缺失/重复/异常值，计算可复核分组与连续变量统计量并给出选型建议 |
| `scripts/render_and_audit_figure.py` | Python 3.9+ stdlib（自动探测 `matplotlib`/`Pillow`） | 审计导出图件（文件非空、PNG 分辨率/DPI `>=300`、长宽比、留白比例、色彩/非空白像素检测）并支持模板出图 |
| `scripts/validate_viz_output.py` | Python 3.9+ stdlib | 10 项确定性校验：契约字段、图件与脚本存在性、DPI 下限、误差线口径明确性、截断基线拦截、图-数数值一致与原文溯源 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端可视化示例说明 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_viz_skill.py` | Python 3.9+ stdlib + `matplotlib`/`PIL`（可选降级） | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入数据（含 SQLite/CSV/字典）与计算基准统计量
python3 -B /skills/weekly-skill/scripts/inspect_and_profile_viz.py \
  --input-dir /input \
  --out /app/work/viz_profile.json \
  --md-out /app/work/viz_profile.md

# 2. 生成可复现绘图脚本 /app/output/plot_figure.py 并导出 SVG/PDF + >=300 dpi PNG
# 3. 审计导出图件的 DPI、留白、色彩与非空像素
python3 -B /skills/weekly-skill/scripts/render_and_audit_figure.py \
  --figures-dir /app/output \
  --out /app/work/figure_audit.json

# 4. 组装 /app/output/result.json 后运行 10 项确定性校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_viz_output.py \
  --case-json /input/case.json \
  --profile-json /app/work/viz_profile.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 类别过多导致坐标轴拥挤 | 分类基数 `> 10` | 自动建议按 Top-N+Other 归并、横向棒棒糖图或分面（Facet），禁用倾斜密集柱图 |
| 柱状图/面积图截断基线 | `baseline != 0` 且图型为 `bar`/`area` | 校验直接拦截；改用散点/点图/区间图并显式标注非零坐标范围 |
| 误差线含义不明 | 缺 `error_bar_type` 或含 `"error bar"` 无 SD/SEM/CI | 校验拦截；强制写明 `SD`、`SEM` 或 `95% CI` 及每组样本量 `n` |
| 图面数值与源表不一致 | `plotted_statistics` 与 `viz_profile.json` 偏差超容差 | 校验报错定位具体组别与指标，重新用源数据运行 `plot_figure.py` |
| 中文乱码或字体缺失 | 含非 ASCII 标签且缺少 CJK 字体探测记录 | 探测系统可用 CJK 字体（`Noto Sans CJK` / `SimHei` / `PingFang SC`）或使用英文/Unicode 安全符号并在 `uncertainties` 说明 |
| 位图分辨率不足 | PNG DPI `< 300` 或分辨率过低 | 校验拒绝；以 `dpi=300`（或 `600` 线图）重导出并同步保留矢量 `.svg`/`.pdf` |
