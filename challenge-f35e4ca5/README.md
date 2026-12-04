# Scientific Figure & Table Evidence Parser (`challenge-f35e4ca5`, Reading 02 — V2)

面向 **阅读02｜科研图表解析** 的多模态科研图表检验、局部裁切与字面原表保真 Skill：提供 `organizer_supplied_scope` 清单与 SHA-256 核对、上下文 `n`/`SD/SEM/CI`/`p` 值自动绑定、基于 `PIL`/`NumPy`/`SVG` 的坐标轴/图例/子图自动裁切与像素标尺叠图（`ruler_overlay.png`）、`linear`/`log10`/`log2`/`dual_y`/比例尺标定及颜色采样，以及防死锁验收器。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步图文解析协议、`/app/output/result.json` 与 `output_contract` 规范、防编造与防死锁红线 |
| `README.md` | 无依赖 | 文件清单、CLI 用法、输出规范与异常处置表 |
| `references/figure-parsing-playbook.md` | 无依赖 | 6 类图型规则、四级 `claims.kind` 分类、未给像素缺口边界 |
| `references/config-schema.json` | 无依赖 | 配置 Schema |
| `references/output-contract-schema.json` | 无依赖 | 对齐 `example-input.json` 的 `/app/output/result.json` 输出 Schema |
| `scripts/inspect_figure_scope.py` | Python 3.9+（可选 `Pillow`） | 自动发现输入目录（可无 `case.json`），校验 SHA-256/尺寸，抽取字面原表并绑定文内图注、`n` 值与误差棒定义 |
| `scripts/digitize_plot_region.py` | Python 3.9+（可选 `Pillow`/`NumPy`） | 自动检测坐标轴框、子图分割槽与主色调，生成轴/图例/子图裁片与像素标尺叠图，支持 SVG 解析与 `linear`/`log10`/`log2`/`dual_y`/比例尺/RGB 采样标定 |
| `scripts/validate_figure_parse_output.py` | Python 3.9+ stdlib | 防死锁校验器：仅在缺失/非法 JSON、空交付、错误 `case_id`、占位符时 `exit 1`，其余一致性检查输出到 `warnings` 并 `exit 0` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 合成端到端图表解析示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json` |
| `tests/test_figure_parse_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试（含图像裁片、标尺叠图、SVG、颜色采样、标定、无 `case.json` 自动发现与防死锁负例）与 Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速开始（Quick Start）

```bash
# 1. 自动发现输入并盘点图片清单、字面原表与上下文绑定
python3 -B /skills/weekly-skill/scripts/inspect_figure_scope.py

# 2. 对每张图片执行结构检测与局部放大裁切（轴/图例/子图/像素标尺叠图）
python3 -B /skills/weekly-skill/scripts/digitize_plot_region.py \
  --inspect-image /input/artifacts/C01-fig1.png

# 3. 交付 /app/output/result.json 后运行防死锁校验
python3 -B /skills/weekly-skill/scripts/validate_figure_parse_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
