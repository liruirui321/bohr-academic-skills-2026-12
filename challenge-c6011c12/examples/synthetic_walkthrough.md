# Synthetic Walkthrough (`challenge-c6011c12`, G01)

本说明演示如何在零外部网络依赖环境下运行风格统一脚本与 10 项审计脚本：

```bash
# 1. 输入盘点与基线提取
python3 scripts/inspect_series_case.py \
  --case-json /input/case.json \
  --out /app/work/inspection.json

# 2. 风格统一、图标嵌入、术语替换与 PNG 预览渲染
python3 scripts/unify_svg_series.py \
  --case-json /input/case.json \
  --out-dir /app/output

# 3. 10 项质量审计（通过返回 exit 0）
python3 scripts/audit_series_output.py \
  --case-json /input/case.json \
  --out-dir /app/output
```

后续在同系列新增 `series_d.svg` 时，只需保持同份 `style.json` / `unified_style_config.json` 重新执行步骤 2 与步骤 3，即可自动继承完全相同的色板、字体、线宽与组件图标规范。
