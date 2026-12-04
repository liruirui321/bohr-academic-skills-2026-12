# Scientific Data Visualization Selection & Verification Playbook

## 1. Chart-Type Decision Matrix

| Data Type | Analysis Goal | Recommended Charts | Rejected Anti-Patterns & Rationale |
| --- | --- | --- | --- |
| Continuous (single/multi-group, `n < 15`) | Group comparison | Bar/dot summary + jittered individual replicate points + explicit SD/95% CI | Naked bar chart ("dynamite plot") hides sample distribution, skewness, and outliers |
| Continuous (`n >= 15`) | Distribution & comparison | Boxplot/violin + overlaid points, histogram (explicit binwidth), or ECDF | Pie/donut chart; bar chart without dispersion or `n` |
| Continuous vs Continuous | Correlation / trend | Scatter plot + regression/LOESS fit + 95% CI band + `r`/`rho` & `n` | Binning continuous predictor into arbitrary bars without justification |
| Ordered Time-Series / Dose | Temporal or dose trajectory | Line + markers + shaded CI/SD ribbon | Unordered grouped bar chart or pie chart |
| Categorical counts/shares | Composition (`k <= 5`) vs (`k > 5`) | Stacked bar (`k <= 5`) or horizontal dot/lollipop (`k > 5`) | 3D pie charts, exploded slices, or area-encoded bubbles for precise comparison |
| Multi-variate matrix | Feature association / clustering | Annotated heatmap (diverging palette centered at 0 for signed metrics, sequential for non-negative) + colorbar units | Unordered rainbow (`jet`) colormap distorting perceptual steps |

## 2. Mandatory Integrity Rules

1. **Zero-Baseline Rule**: Bar and area encodings derive visual magnitude from length/area starting at `0`. Truncating a bar axis below the minimum data value exaggerates relative differences and is forbidden. If narrow high-value ranges matter (e.g., `98.1–99.4%`), switch to a dot/lollipop/point-interval plot and mark the axis span explicitly.
2. **Error Bar Disclosure**: Never draw error bars without specifying whether whiskers represent `SD` (sample dispersion), `SEM` (precision of mean), or `95% CI` (confidence interval), alongside per-group `n`.
3. **Log Scale Clarity**: Log10/Log2 axes must explicitly state the base in the axis title/ticks, show minor log ticks, and explain how `<= 0` observations were handled (excluded with count logged, or pseudo-count disclosed).
4. **Dual-Axis Guardrail**: Avoid dual y-axes unless physically linked (e.g., `°C` and `K`, or paired unit conversion) or clearly differentiated with color-matched axes and an explicit caution against visual slope comparison; prefer stacked/aligned two-panel facets.
5. **Colorblind & Grayscale Readability**: Use Okabe-Ito or NPG Nature palettes; pair color with shape/linestyle/direct labels when `>= 3` series overlap; keep legend and label backgrounds transparent; mute reference/control series in slate gray (`#94A3B8`).
6. **Publication Export Floor**: Export both editable vector (`.svg` or `.pdf`) and raster `.png` (`>= 300 dpi`) sized to single-column (`89 mm` / `3.5 in`) or double-column (`183 mm` / `7.2 in`), removing top/right spines and keeping minimum text `>= 6.5 pt`.
