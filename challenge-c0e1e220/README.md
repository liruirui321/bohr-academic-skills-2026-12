# Statistical Analysis & Result Interpreter (`challenge-c0e1e220`, v2.0.0)

本 Skill 面向 **统计分析与结果解读（`challenge-c0e1e220`）**，提供面向 CSV/TSV/JSON/SQLite 数据库及多格式数据字典（`.md`/`.txt`/`.json`/`.csv`）的高性价比可复现统计流水线（`< 2s`）：
- **自动输入发现与口径审计**：自动探测 `/input`、`/app/input`、`./input` 或当前目录，容错缺失 `case.json` 与多编码文件；提取字段单位（缺失标为 `unit_not_reported`），识别 `-999`/`NA`/`ND`/`<LOD` 哨兵（绝不当作 `0`）、精确重复行、IQR 离群点与零方差列。
- **纯 stdlib 精确分布引擎**：内置 `betainc` 与 `gammaincc`，即使在无 `scipy` 环境下也能给出 6 位以上精度的 Student/Welch `t`、`F` 与卡方 `p` 值以及精确 `t_crit` 95% CI。
- **完整假设检验路由**：覆盖双组检验、多组检验（ANOVA / Kruskal-Wallis，`p < 0.05` 时自动触发 Holm 校正 Welch `t` / Mann-Whitney `U` 事后两两比较）、双变量数值相关（正态/离群点路由 Pearson `r` vs Spearman `rho`，附 Fisher-z 95% CI 与 `R^2`）及分类变量卡方检验 + Cramér's `V`。
- **非阻塞确定性校验**：`validate_stats_output.py` 仅对缺失/非法 `result.json`、空交付或缺失 `output_contract`、`case_id` 不匹配、未替换占位符返回 `exit 1`（`critical_errors`）；所有统计规范与风格建议降级为 `warnings[]`（`exit 0`），避免评审死锁。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步中英双语高信噪比统计分析与解读协议 |
| `README.md` | 无依赖 | 资源清单、快速调用、输入输出契约与异常处理表 |
| `references/statistical-decision-tree.md` | 无依赖 | 正态性/方差齐性检验决策树、效应量匹配与区间解读规范 |
| `references/test-selection-rules.json` | 无依赖 | 机器可读检验路由表（含事后比较、相关与卡方）及禁用过界表述词表 |
| `references/config-schema.json` | 无依赖 | 统计引擎配置 Schema（`alpha`、多重校正方法、`seed`） |
| `references/output-schema.json` | 无依赖 | `result.json` 描述统计、推断检验、事后比较、效应量与 CI 输出契约 |
| `scripts/run_stats_pipeline.py` | Python 3.9+ stdlib（可选 `scipy`） | 自动发现输入与数据字典单位、去重与哨兵审计、`betainc` 精确分布计算、全套假设检验路由 |
| `scripts/validate_stats_output.py` | Python 3.9+ stdlib | 非阻塞校验：区分 `critical_errors`（exit 1）与建议性统计规范 `warnings[]`（exit 0） |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端统计分析示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_stats_skill.py` | Python 3.9+ stdlib | Harbor 合规 + `betainc` 精度 + SQLite/CSV/相关/事后/缺 `case.json` + 阻塞与非阻塞校验全覆盖 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 自动发现输入并运行统计盘点、假设检验与事后/相关分析
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/run_stats_pipeline.py \
  --out /app/work/stats_analysis.json \
  --md-out /app/work/stats_report.md

# 2. 生成 /app/output/result.json 及 case.json 中 output_contract 要求的文件

# 3. 运行非阻塞校验（critical_errors=[] 时 exit 0，统计建议写入 warnings[]）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_stats_output.py \
  --analysis-json /app/work/stats_analysis.json \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置方式 |
| --- | --- | --- |
| 缺少 `case.json` 或路径非标准 | `case_json_found=false` | 自动扫描 `/input`、`./input` 与当前目录并平稳运行，不抛 traceback |
| 缺失字段单位或出现 `-999`/`NA`/`ND`/`<LOD` | 数据字典无记录或哨兵命中 | 哨兵不转为 `0` 并单列统计；缺单位记为 `unit_not_reported` |
| 三组及以上误用两样本 `t` 检验 | `group_count >= 3` 且含 `t_test` | 自动路由 ANOVA / Kruskal-Wallis + Holm 事后比较；校验记入 `warnings[]` |
| 组内方差为零或样本量过小 (`n < 3`) | `zero_variance_columns` / `n < 3` | 跳过分母为零检验并写入 `skipped_tests` 与 `uncertainties[]` |
| `p < 0.05` 夸大为“证明有效” | 结论出现 `proves` / `证明有效` | 校验给出 `warnings[]` 提示，改写为结合效应量与 95% CI 的审慎表述 |
