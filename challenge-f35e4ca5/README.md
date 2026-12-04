# Scientific Figure & Table Evidence Parser (`challenge-f35e4ca5`, Reading 02)

本 Skill 面向 **阅读02｜科研图表解析（`challenge-f35e4ca5`）**，围绕 **读得准、提得全、讲得清、交得出** 四项核心要求，提供 `organizer_supplied_scope` 清单核对（SHA-256 与像素审计）、`material.json` 字面原表保真提取、线性/对数/双轴标定与像素数字化误差估计、图像类型判别（照片/示意图 vs 定量图）以及 `claims` 四级认识论区分（直接可读 / 原表字面值 / 合理推断 / 无法确定）。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步科研图表与原表解析协议及防编造/防跨图错配红线 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输出契约与异常处理表 |
| `references/figure-parsing-playbook.md` | 无依赖 | 5 类图型解析细则、坐标轴/对数/比例尺标定规则、未给像素缺口边界 |
| `references/config-schema.json` | 无依赖 | 解析与校验配置 Schema（SHA-256 强制校验、像素误差容限等） |
| `references/output-contract-schema.json` | 无依赖 | 对齐 `example-input.json` 的 `/app/output/result.json` 输出契约 Schema |
| `scripts/inspect_figure_scope.py` | Python 3.9+ stdlib（可选 `Pillow`） | 盘点 `/input`、`organizer_supplied_scope` 图片与 `required_literal_source_table_ids`，校验 SHA-256/尺寸并分离“未提供图片的文本图注缺口” |
| `scripts/digitize_plot_region.py` | Python 3.9+ stdlib | 基于双锚点标定（支持 `linear`/`log10` 与比例尺换算）输出带 `is_approximate: true` 与误差边界的坐标读数 |
| `scripts/validate_figure_parse_output.py` | Python 3.9+ stdlib | 10 项确定性校验：契约字段、必做图与原表覆盖、SHA-256 一致、禁止把缺失单位当无量纲、禁止对未给图编造数据点与占位符 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端图表解析示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_figure_parse_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点必做图片清单、校验 SHA-256、抽取 material.json 字面原表与未提供图注缺口
python3 -B /skills/weekly-skill/scripts/inspect_figure_scope.py \
  --input-dir /input \
  --out /app/work/figure_scope_inventory.json \
  --md-out /app/work/figure_scope_inventory.md

# 2. （可选，定量曲线/比例尺读取）像素到数据坐标标定
python3 -B /skills/weekly-skill/scripts/digitize_plot_region.py \
  --spec /app/work/digitize_spec.json \
  --out /app/work/digitized_points.json

# 3. 产出 /app/output/result.json 后运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_figure_parse_output.py \
  --case-json /input/case.json \
  --inventory-json /app/work/figure_scope_inventory.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 论文文本有图注但未提供对应图片 | 文本出现 `Fig. N` 未列入 `required_actual_image_files` | 记入 `unprovided_objects_gaps`，明确缺口说明；严禁构造点/轴/误差线 |
| 照片或结构示意图无定量坐标轴 | `figure_type == "photo_or_schematic"` | 将 `axes_and_units.applicable` 设为 `false`（`"not_applicable"`），仅提取结构部件与比例尺 |
| 缺失单位或误差线未定义 | 轴/表头无单位文本或误差线未标 SD/SEM/CI | 记为 `"unit_not_reported"` / `"error_definition_unreported"`，严禁标注 `"dimensionless"` |
| 图片 SHA-256 不匹配或缺失 | `sha256_match == false` 或 `exists == false` | 标记 `status: "input_error"` 或 `"partial"` 并在 `uncertainties` 报告 |
| 像素读数存在刻度分辨率限制 | 由 `digitize_plot_region.py` 标定换算 | 强制标记 `is_approximate: true` 并附像素级误差范围 `±Δx, ±Δy` |
