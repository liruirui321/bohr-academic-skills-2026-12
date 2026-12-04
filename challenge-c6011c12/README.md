# Scientific Series Asset Reuse & Style Unification (`challenge-c6011c12`, G01)

本 Skill 面向 **科研绘图｜G01｜系列图的素材与风格统一（`challenge-c6011c12`）**，通过“输入契约解析 + Style Token 冻结 + SVG 矢量统一样式注入/素材嵌入/术语规范 + 10 项确定性质量审计”，确保系列多张科研图稿（含后续新增或替换图稿）在配色、字体、线宽、图标复用与术语上高度一致，同时 100% 保留原有科学节点、连线方向与版面朝向。

---

## 1. M01 资源清单与版本说明（v1.0.0）

| 路径 | 版本 | 来源与依赖 | 职责说明 |
| --- | :-: | --- | --- |
| `SKILL.md` | `1.0.0` | 原创核心规范 | YAML frontmatter、SVG 主路径与光栅回退路径、10 项审计门禁与 `result.json` 交付规范 |
| `README.md` | `1.0.0` | 原创交付文档 | M01 资产表、Harbor 路径约定、PNG 渲染器回退表与限制说明 |
| `references/series-unification-playbook.md` | `1.0.0` | 原创科研系列图规范手册 | 4 维评分对齐、Style Token 映射、图标 `<g>` 嵌入规则与 10 点防踩坑清单 |
| `references/output-schema.json` | `1.0.0` | 原创交付契约 | `/app/output/result.json` 与产物路径 Schema |
| `references/config-schema.json` | `1.0.0` | 原创配置契约 | `render_png`、`strict_node_preservation`、`enforce_terms_csv`、`embed_assets_inline` 与 Okabe-Ito 回退色板 |
| `scripts/inspect_series_case.py` | `1.0.0` | Python 3.9+ 标准库（零第三方依赖） | 递归扫描 `case.json`、系列 SVG、`style.json`、`assets_map.json`、`terms.csv`，统计节点数、朝向、色值与字体 |
| `scripts/unify_svg_series.py` | `1.0.0` | Python 3.9+ 标准库（PNG 预览按可用调用 `rsvg-convert`/`cairosvg`） | 抽取并写出可复用 `unified_style_config.json`，统一全系列字体/色板/线宽，嵌入 `assets_map` 图标，替换 `terms.csv` 术语并生成 `result.json` |
| `scripts/audit_series_output.py` | `1.0.0` | Python 3.9+ 标准库（零第三方依赖） | 10 项确定性质量审计：契约键全量校验、SVG XML 校验、基础节点/连线零丢失、朝向一致、跨图字体/色值统一、图标嵌入、术语替换、PNG 文件头校验 |
| `examples/synthetic_walkthrough.md` | `1.0.0` | 合成非剧透演示说明 | 完整命令行复现步骤 |
| `examples/synthetic_result_sample.json` | `1.0.0` | 合成 `result.json` 示例 | 展示多图统一输出与复用配置字段 |
| `GITHUB_URL.txt` | `1.0.0` | 竞赛要求 | 公开 GitHub 目录链接 |

---

## 2. 运行方式与环境说明

- **核心零依赖**：`inspect_series_case.py`、`unify_svg_series.py`（生成可编辑 SVG 与复用配置）与 `audit_series_output.py` 全部仅使用 Python 3.9+ 标准库。
- **PNG 预览渲染降级链**：优先尝试 `rsvg-convert` → `cairosvg` → `inkscape`；若沙箱仅提供标准库，脚本仍完整交付可编辑 SVG、复用 JSON 配置与 `result.json`，并在 `result.json` 的 `audit`/`runtime` 如实注明未安装光栅化器。
- **一键执行与自检**：
  ```bash
  python3 /skills/weekly-skill/scripts/inspect_series_case.py --case-json /input/case.json --out /app/work/inspection.json
  python3 /skills/weekly-skill/scripts/unify_svg_series.py --case-json /input/case.json --out-dir /app/output
  python3 /skills/weekly-skill/scripts/audit_series_output.py --case-json /input/case.json --out-dir /app/output
  ```
