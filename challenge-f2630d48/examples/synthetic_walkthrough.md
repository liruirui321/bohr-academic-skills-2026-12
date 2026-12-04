# Synthetic Walkthrough (`challenge-f2630d48`, G04)

```bash
# 1. 输入盘点与语种策略识别
python3 scripts/inspect_text_figure_case.py \
  --case-json /input/case.json \
  --out /app/work/inspection.json

# 2. 按 edit_plan.json 定点局部擦除、字体适配、自动折行并输出 figure.png + labels_check.json + result.json
python3 scripts/apply_text_and_bilingual_layout.py \
  --case-json /input/case.json \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output

# 3. 10 项确定性文字、符号、语种与碰撞审计
python3 scripts/audit_text_figure_output.py \
  --case-json /input/case.json \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output
```
