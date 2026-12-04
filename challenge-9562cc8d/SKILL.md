---
name: scientific-data-visualizer
version: 2.0.0
description: >-
  Reproducible publication-grade scientific data visualization skill (challenge-9562cc8d, V2).
  Bilingual (CN+EN) 4-step workflow: auto-discovers and profiles CSV/TSV/JSON/SQLite tables
  and data dictionaries (<2s), enforces chart-selection and zero-baseline/log-scale rules,
  applies colorblind-safe Okabe-Ito/NPG palettes, transparent legend backgrounds, 89/183mm
  journal layout, and CJK-safe fonts, exports >=300 dpi PNG + SVG/PDF with reproducible code,
  runs visual pixel/clipping/whitespace QC, and validates deliverables without retry loops.
---

# Scientific Data Visualizer / 科研数据可视化 (`challenge-9562cc8d`, V2)

Turn raw research tables, SQLite databases, and data dictionaries into publication-ready figures, reproducible code, and verifiable `/app/output/result.json` deliverables. Work under `/app/work` and `/app/output` (auto-discovered locally if `/app` is absent). Never fabricate missing data, drop outliers silently, or loop on advisory validator warnings.

将原始科研数据表、SQLite 数据库与数据字典转化为可直接投稿的规范图表、可复跑绘图代码与可核验的 `/app/output/result.json`。所有输入与统计均须以实际文件为依据，严禁伪造数据、静默删改异常值或陷入校验死循环。

---

## Single-Pass Execution Contract / 单轮不死循环执行规范

1. **Profile once** (`inspect_and_profile_viz.py`) -> inspect schemas, units, skewness, log-scale candidates, and `plot_ready_specs`.
2. **Select & encode** -> apply chart matrix, anti-pattern rejections, zero-baseline/log rules, Okabe-Ito/NPG palette, and 89/183 mm layout.
3. **Render & Visual Audit QC** -> run standalone `/app/output/plot_figure.py` (`>=300 dpi` PNG + SVG/PDF), then run `render_and_audit_figure.py` once (fix only if a figure is missing/blank or visibly clipped).
4. **Assemble & validate once** -> write `/app/output/result.json` honoring `case_id` and dynamic `output_contract`, then run `validate_viz_output.py` once (`exit 0` unless a critical missing/empty/mismatched/placeholder error occurs).

---

## Step 1 — Profile Inputs, Data Dictionary & Assumptions / 盘点数据、字典与统计前提

Run the `< 2s` stdlib profiler (auto-discovers `/input`, `/app/input`, `./input`, or cwd if flags omitted):

```bash
python3 -B /skills/weekly-skill/scripts/inspect_and_profile_viz.py \
  --input-dir /input --out /app/work/viz_profile.json --md-out /app/work/viz_profile.md
```

Check `/app/work/viz_profile.json` before writing any plot code:
- **Contract & schema**: `case_id`, dynamic `output_contract`, `data_dictionary_columns` (units & field meanings from `.md`/`.txt`/`.json`/`.csv`), and `sqlite_relationships` (foreign keys / shared join keys across multi-table SQLite DBs).
- **Data quality (数据口径)**: Missing/sentinel tokens (`NA`, `ND`, `-999`, `<LOD`), exact duplicates, zero-variance columns, IQR outliers, skewness (`|skew| > 1`), and `log_scale_candidate` (`max/min > 50` and `min > 0`).
- **Precomputed `plot_ready_specs`**: Use exact `grouped_stats` (`n`, `mean`, `sd`, `sem`, `ci95`, `median`, `iqr`), recommended `89 mm` / `183 mm` figure size, axis labels with units, parametric vs non-parametric recommendation, and caption template.
- **No silent imputation**: Report any excluded/missing/non-positive records in `cleaning_and_rules` and `uncertainties`.

---

## Step 2 — Select Chart Type, Encoding & Journal Layout / 图表选型、编码与期刊版式

Consult [viz-selection-playbook.md](references/viz-selection-playbook.md) and [palette-and-journal-specs.json](references/palette-and-journal-specs.json):

| Data & Goal / 数据与目的 | Recommended Chart / 推荐图型 | Rejected Anti-Patterns / 明确拒选反模式 |
|---|---|---|
| Group comparison (`n < 15`) | Bar/dot summary + jittered replicate points + explicit `SD` or `95% CI` | Naked "dynamite" bar chart hiding spread/outliers; pie chart |
| Distribution (`n >= 15`) | Boxplot / violin + overlaid points, histogram (state binwidth), or ECDF | Bar-only without dispersion or `n`; 3D pie/bar |
| Ordered time / dose series | Line + markers + shaded `SD`/`95% CI` ribbon | Unordered grouped bars; pie chart |
| Bivariate correlation | Scatter + regression/LOESS fit + 95% CI band + equation, `r`/`rho`, `n` | Arbitrarily binned bar chart |
| High cardinality (`k > 10`) | Horizontal dot/lollipop chart, Top-N + `"Other"`, or small-multiple facets | Cramped rotated x-labels; exploded/3D pie |
| Multivariate matrix | Annotated heatmap (diverging centered at 0, or sequential) + unit colorbar | Rainbow (`jet`) colormap |

Mandatory visual rules (必守视觉铁律):
- **Zero-baseline / 基线规则**: Linear bar and area charts MUST start at `0` (`baseline_zero_respected: true`). For narrow high-value ranges (e.g., `98.1–99.4%`), switch to dot/lollipop/interval plot and disclose the non-zero axis span.
- **Log scale / 对数轴**: When `log_scale_candidate=true` (`max/min > 50`), explicitly label `log10` or `log2` in the axis title, enable minor log ticks, and state how `<= 0` values were handled.
- **Dual-axis guardrail / 双轴限制**: Avoid dual y-axes unless physically linked (e.g., `°C` / `K`); otherwise stack aligned facet panels.
- **Colorblind & grayscale safety / 色盲与灰度可读**: Use Okabe-Ito (`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#E69F00`, `#56B4E9`) or NPG (`#3C5488`, `#E64B35`, `#00A087`, `#4DBBD5`, `#F39B7F`), mute controls/baselines in slate gray (`#94A3B8`), pair hue with marker shape/linestyle for `>= 3` series, and keep category-to-color mapping consistent across panels.
- **Clean typography & transparent legend / 透明图例与排版**: Set `legend(frameon=False)` or `framealpha=0.0` (transparent legend/label background), remove `top` and `right` spines, use `#1E293B` dark slate ticks, enforce `89 mm` (`3.5 in`) single-column or `183 mm` (`7.2 in`) double-column width, and keep minimum font `>= 6.5 pt` (`8 pt` recommended).
- **CJK font safety / 中文防乱码**: When labels contain Chinese characters, configure `rcParams["font.sans-serif"]` with fallback list `["Noto Sans CJK SC", "PingFang SC", "SimHei", "Microsoft YaHei", "Arial Unicode MS", "DejaVu Sans"]` and `rcParams["axes.unicode_minus"] = False`; log any fallback in `uncertainties`.
- **Error bar & unit clarity / 误差线与单位**: Every error bar MUST explicitly state `SD`, `SEM`, or `95% CI` (or `IQR`), per-group `n`, and physical unit in axis labels and caption.

---

## Step 3 — Render Reproducible Figure & Visual Audit QC / 可复现出图与视觉质检

1. Write standalone `/app/output/plot_figure.py` (pinned seed, explicit `/input` paths, explicit `rcParams`, `dpi=300`, `bbox_inches="tight"`, `pad_inches=0.06` to prevent label clipping) and execute it to export **both** raster `.png` (`>= 300 dpi`) and vector `.svg` (or `.pdf`).
2. Run the Visual Audit QC once:

```bash
python3 -B /skills/weekly-skill/scripts/render_and_audit_figure.py \
  --out-dir /app/output --out /app/work/figure_audit.json
```

Inspect `figure_audit.json`:
- **Critical errors (`exit 1`)**: Missing figures, 0-byte/corrupt files, or blank canvas. Must fix and re-render.
- **Advisory warnings (`exit 0`)**: Edge ink clipping on outermost 2px border (`edge_clipped_2px`), low ink bounding-box coverage / excessive whitespace, PNG physical DPI `< 300`, or SVG missing `viewBox`/`<text>`. Adjust `pad_inches` / `tight_layout()` / `dpi=300` only if clipping or DPI warning indicates real truncation.

---

## Step 4 — Assemble `result.json` & Single-Pass Validation / 汇总交付与单次校验

Write `/app/output/result.json` following [output-schema.json](references/output-schema.json):
- **Required contract keys**: exact `case_id`, all fields/paths requested by `case.json`'s `output_contract`, `status` (`"success" | "partial" | "cannot_determine" | "failed"`), and non-empty `status_reason`.
- **`result`**: `dataset_summary`, `cleaning_and_rules`, `chart_selection` (`recommended_chart`, `rationale`, `rejected_alternatives[]`), `visual_encoding` (`x_axis`, `y_axis`, `baseline_zero_respected`, `palette_name`, `cvd_safe`), `plotted_statistics[]` (exact `n`, `summary_metric`, `summary_value`, `error_bar_type` matching `viz_profile.json`), `annotations_and_caption` (standalone `figure_caption`, `units`, `sample_size_note`), `figure_artifacts[]`, and `reproducibility` (`script_path`, `seed`).
- **`evidence[]` & `uncertainties[]`**: Verbatim excerpts grounded in `/input` files/schemas; honest notes on missing units, small `n`, outliers, non-positive values on log scale, or missing fonts. Zero placeholder tokens (`TODO`, `TBD`, `FIXME`, `placeholder`, `[insert`).

Run the non-deadlocking validator **once**:

```bash
python3 -B /skills/weekly-skill/scripts/validate_viz_output.py \
  --case-json /input/case.json --profile-json /app/work/viz_profile.json \
  --out-dir /app/output --out /app/work/validation_report.json
```

- Returns `{"valid": true, "critical_errors": [], "warnings": [...], "advisory_count": ...}` and exits `0` whenever `critical_errors` is empty (missing/invalid `result.json`, empty deliverable/`output_contract` file, `case_id` mismatch, or placeholder text).
- Do NOT enter retry loops on advisory `warnings[]`; inspect once and deliver cleanly.

---

## Scope & Failure Handling / 适用边界与异常处理

- **In scope**: Scientific tabular/SQLite visualization, chart-type selection, channel encoding, statistical annotation, journal-spec export, and numeric parity / visual QC.
- **Out of scope**: Experimental design, novel statistical test invention, manuscript prose writing, or post-hoc raster retouching in Photoshop.
- **Fallback on partial/blocked inputs**: If data tables are empty or unreadable, set `status` to `"partial"` or `"cannot_determine"`, record exact file/query diagnostics in `status_reason` and `uncertainties`, and still write valid `/app/output/result.json` without fabricating values.
