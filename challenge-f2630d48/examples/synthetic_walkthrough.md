# Synthetic Walkthrough (`challenge-f2630d48`, G04)

```bash
# 1. 自动发现输入并完成语种策略识别（也可显式传 --case-json / --input-dir）
python3 -B scripts/inspect_text_figure_case.py \
  --out /app/work/inspection.json \
  --write-plan /app/work/edit_plan.json

# 2. 按 edit_plan.json 定点局部擦除、原子化折行、锁死非目标像素并输出 figure.png + labels_check.json + result.json
python3 -B scripts/apply_text_and_bilingual_layout.py \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output

# 3. 10 项确定性文字、符号、语种、像素不变性与碰撞审计
python3 -B scripts/audit_text_figure_output.py \
  --plan-json /app/work/edit_plan.json \
  --out-dir /app/output
```
