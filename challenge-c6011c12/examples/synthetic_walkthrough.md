# Synthetic Walkthrough (`challenge-c6011c12`, G01)

Run inside any case directory (or pass `--input-dir` / `--case-json` explicitly); scripts auto-discover `[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]`, skipping empty or hidden-only directories:

```bash
# 1. Inspect series inputs & style/assets/terms
python3 -B scripts/inspect_series_case.py --out /app/work/inspection.json

# 2. Unify series SVGs, freeze unified_style_config.json, embed icons, apply terms.csv & render PNGs
python3 -B scripts/unify_svg_series.py --out-dir /app/output --work-dir /app/work

# 3. Run 10-point geometric, visual & contract QA (exit 0 on pass)
python3 -B scripts/audit_series_output.py --out-dir /app/output --out /app/work/audit_report.json
```

When adding or replacing `series_d.svg` later, rerun steps 2–3 against the same `style.json` / `unified_style_config.json` to preserve identical palette, typography, stroke widths, and embedded assets.
