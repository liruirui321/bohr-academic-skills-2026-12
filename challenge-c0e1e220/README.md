# Statistical Analysis & Result Interpreter (`challenge-c0e1e220`)

本 Skill 面向 **统计分析与结果解读（`challenge-c0e1e220`）**，提供面向 CSV/TSV/JSON/SQLite 数据库及数据字典的可复现统计流水线：先盘点口径、缺失值、重复记录与单位，再执行正态性与方差齐性假设检验并路由至匹配的推断方法（Welch `t` / Mann-Whitney `U` / ANOVA / Kruskal-Wallis / Pearson / Spearman），强制附带多重比较校正、效应量、95% 置信区间与克制的结果解读。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步假设驱动统计分析与结果解读协议 |
| `README.md` | 无依赖 | 资源清单、快速调用、输入输出契约与异常处理表 |
| `references/statistical-decision-tree.md` | 无依赖 | 正态性/方差齐性检验决策树、效应量匹配与区间解读规范 |
| `references/test-selection-rules.json` | 无依赖 | 机器可读检验路由表、多重比较校正规则与禁用过界表述词表 |
| `references/config-schema.json` | 无依赖 | 统计引擎配置 Schema（显著性水平 `alpha`、多重校正方法、随机种子） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 描述统计、推断检验、效应量与 CI 输出契约 Schema |
| `scripts/run_stats_pipeline.py` | Python 3.9+ stdlib（自动探测 `scipy`/`numpy`） | 读取 CSV/TSV/JSON/SQLite，计算描述统计、正态性/Levene 假设检验、自动路由双组/多组/相关检验、Holm 校正与效应量 |
| `scripts/validate_stats_output.py` | Python 3.9+ stdlib | 10 项确定性校验：样本守恒、描述统计一致、假设检验前置、`k>=3` 禁误用两样本 `t`、多重校正、效应量/CI 完备、禁用 `"证明有效"` 过界结论 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端统计分析示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_stats_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 运行自动化统计口径盘点、描述统计与假设检验路由
python3 -B /skills/weekly-skill/scripts/run_stats_pipeline.py \
  --input-dir /input \
  --out /app/work/stats_analysis.json \
  --md-out /app/work/stats_report.md

# 2. 基于 stats_analysis.json 撰写结构化解读 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_stats_output.py \
  --case-json /input/case.json \
  --analysis-json /app/work/stats_analysis.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 三组及以上误用两样本 `t` 检验 | `groups >= 3` 且 `test_name` 含 `t_test` | 校验直接拦截；改用 ANOVA（正态齐性）或 Kruskal-Wallis `H` 检验 |
| 正态性或方差齐性不成立 | `normality_ok=false` 或 `homoscedasticity_ok=false` | 自动切换 Welch `t`、Mann-Whitney `U` 或 Kruskal-Wallis，并在结果写明前提依据 |
| 组内方差为零或样本量过小 (`n < 3`) | `sd == 0` 或 `n < 3` | 跳过分母为零检验并标记 `cannot_compute`，在 `uncertainties` 报告样本不足 |
| 多重比较未校正 | `len(inferential_tests) >= 2` 缺 `adjusted_p_value` | 强制执行 Holm-Bonferroni 或 BH-FDR 校正并保留原始 `p_value` |
| 缺失字段单位或出现 `-999`/`NA` | 字典缺单位或哨兵字符命中 | 严禁把 `-999`/`NA` 当作 `0`；单位记为 `unit_not_reported` 并提示人工确认 |
| `p < 0.05` 夸大为“证明有效” | 结论出现 `proves` / `证明有效` | 校验拦截；改写为结合效应量、95% CI 与研究设计的审慎统计表述 |
