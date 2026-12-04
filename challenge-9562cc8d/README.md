# Scientific Data Visualizer (`challenge-9562cc8d`, V2)

本 Skill 面向 **科研数据可视化（`challenge-9562cc8d`）**，提供从原始数据表 / 多表 SQLite 数据库与数据字典自动盘点、偏度与对数量纲识别、图表选型与反模式拦截、色盲友好与期刊栏宽编码、矢量与 `>=300 dpi` 位图导出、边缘裁剪/留白视觉质检，到无死锁确定性校验的全链路可复现工作流。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 中英双语 4 步核心工作流协议（单轮执行、无重试死循环） |
| `README.md` | 无依赖 | 资源清单、快速调用、V2 特性说明与异常处理表 |
| `references/viz-selection-playbook.md` | 无依赖 | 图型选择矩阵、反模式拒选规则、坐标轴/误差线/图注规范 |
| `references/palette-and-journal-specs.json` | 无依赖 | Okabe-Ito / NPG Nature 色盲友好色板、89/183mm 期刊栏宽/字号/DPI 规范 |
| `references/config-schema.json` | 无依赖 | 分析与审计配置 Schema（DPI 下限、色板、小样本阈值、最大类别数） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 与可视化复现证据输出契约 Schema |
| `scripts/inspect_and_profile_viz.py` | Python 3.9+ stdlib | `<2s` 自动探测输入与字典（`.md`/`.txt`/`.json`/`.csv`），盘点 CSV/TSV/JSON 与多表 SQLite 关系，检测偏度/离群值/对数轴候选（`max/min > 50`），输出 `plot_ready_specs` |
| `scripts/render_and_audit_figure.py` | Python 3.9+ stdlib（自动探测 `Pillow`，含纯 PNG 像素回退） | `<2s` 视觉质检：检测空白画布、外围 2px 边缘墨迹裁剪（edge clipping）、墨迹包围盒覆盖率/过度留白、PNG 物理 DPI（`>=300`）与 SVG `viewBox`/`<text>` |
| `scripts/validate_viz_output.py` | Python 3.9+ stdlib | 非死锁校验器：仅在缺少/损坏 `result.json`、`result` 或 `output_contract` 路径交付物为空、`case_id` 不匹配或含未替换占位符时返回 `exit 1`；其余规范/一致性质检输出为 `warnings[]`（`exit 0`） |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端 4 步可视化示例说明 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_viz_skill.py` | Python 3.9+ stdlib + `matplotlib`/`PIL`（可选） | Harbor 合规检查、SQLite/CSV+字典正向流、缺省 `case.json` 容错、视觉质检测试、4 类阻断失败与多类 `warnings[]` 诊断测试 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤（V2 四步单轮流水线）

```bash
# Step 1: 盘点输入数据、字典语义与统计前提（所有参数均支持自动探测）
python3 -B /skills/weekly-skill/scripts/inspect_and_profile_viz.py \
  --input-dir /input --out /app/work/viz_profile.json --md-out /app/work/viz_profile.md

# Step 2-3: 编写可复现绘图脚本 /app/output/plot_figure.py 导出 >=300 dpi PNG + SVG，并做视觉质检
python3 -B /app/output/plot_figure.py
python3 -B /skills/weekly-skill/scripts/render_and_audit_figure.py \
  --out-dir /app/output --out /app/work/figure_audit.json

# Step 4: 组装 /app/output/result.json 后单次运行无死锁校验
python3 -B /skills/weekly-skill/scripts/validate_viz_output.py \
  --case-json /input/case.json --profile-json /app/work/viz_profile.json \
  --out-dir /app/output --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置方式 |
| --- | --- | --- |
| 类别过多导致坐标轴拥挤 | 分类基数 `> 10` | 建议按 Top-N+Other 归并、横向棒棒糖图或分面（Facet），禁用倾斜密集柱图 |
| 柱状图/面积图截断基线 | `baseline != 0` 且图型为 `bar`/`area` | 校验发出 `warnings`；改用点图/区间图并显式标注非零坐标范围 |
| 强偏态或量纲跨度过大 | `abs(skewness) > 1` 或 `max/min > 50` | `plot_ready_specs` 自动提示非参数 `median + IQR` 或显式 `log10` 坐标轴与 `<=0` 处置说明 |
| 标签/标题边缘被裁切 | `edge_clipped_2px` 非空 | 视觉质检发出 `warnings`；重出图时加 `bbox_inches='tight', pad_inches=0.06` |
| 中文乱码或字体缺失 | 含非 ASCII 标签 | 优先探测 `Noto Sans CJK SC` / `PingFang SC` / `SimHei` 并设 `axes.unicode_minus=False`，在 `uncertainties` 留痕 |
| 缺省 `case.json` 或多编码 CSV | 无 `case.json` 或 GB18030/分号分隔 | 盘点器与校验器自动回退扫描且不报错崩溃，`warnings` 记录缺失元信息 |
