# Paper Reproduction & Method Verifier (`challenge-da62e8d4`)

本 Skill 面向 **科研阅读｜论文复现与方法验证（`challenge-da62e8d4`）**，聚焦 **参数 / 代码 / 指标验算与差异归因** 子场景，提供零第三方 Python 依赖（Python 3.9+ 标准库）的工作区盘点、环境快照、参数来源对齐、候选数值方法安全执行、事前容差比对与差异归因校验流程，围绕 **找得齐、跑得对、对得上、讲得清** 四大指标，杜绝未登记缺项、静默使用默认值、超容差强行宣称复现成功、以及混淆合成验算与原作者全量实验等失效模式。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步论文复现与方法验算协议及诚实边界红线 |
| `README.md` | 无依赖 | 资源清单、CLI 调用方式、输入输出契约与异常恢复表 |
| `references/repro-verification-playbook.md` | 无依赖 | 参数来源分级、事前容差计算口径、候选方法对比与复现分级结论规则 |
| `references/discrepancy-taxonomy.json` | 无依赖 | 机器可读差异归因分类表与参数来源标签字典 |
| `references/config-schema.json` | 无依赖 | 复现核查器配置 Schema（执行超时、容差校验、严格环境快照） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 复现结论、参数表与指标对比 Schema |
| `scripts/inspect_repro_workspace.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点 `/input` 文件哈希、环境快照、参数/容差契约，并安全执行候选数值脚本 |
| `scripts/validate_repro_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：环境快照、参数来源标注、容差算术一致性、差异归因完整性、逐字回溯与防越界检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_repro_skill.py` | Python 3.9+ stdlib | 单元测试 + 9 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入文件、环境快照与候选方法（不自动执行脚本）
python3 -B /skills/weekly-skill/scripts/inspect_repro_workspace.py \
  --input-dir /input \
  --out /app/work/repro_audit.json \
  --md-out /app/work/repro_report.md

# 2. 若需受控运行 /input 中的候选数值脚本并记录日志与输出
python3 -B /skills/weekly-skill/scripts/inspect_repro_workspace.py \
  --input-dir /input \
  --exec-candidates \
  --out /app/work/repro_audit.json \
  --md-out /app/work/repro_report.md

# 3. 输出 /app/output/result.json 后运行 10 项确定性校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_repro_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/repro_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 原论文仓库或原始数据集缺失 | `missing_artifacts[]` 非空 | 保留缺项清单并标注 `cannot_determine` / `partially_reproducible`，严禁宣称已完成原仓库全量复现 |
| 正文、附录与代码默认值冲突 | `parameter_table` 存在多值不一致 | 标为 `conflict_unresolved` 或 `default_fallback`，记录各自定位页码/代码行并测试敏感性 |
| 候选数值脚本依赖缺失或运行超时 | `exit_code != 0` 或 `timed_out: true` | 保留原始 `stderr` 截断日志与环境快照，标明阻塞依赖并给出降级/人工接管指引 |
| 实测指标超出事前容差 | `abs_diff > abs_tol` (`within_tolerance: false`) | 强制要求在 `discrepancy_attributions[]` 给出具体归因码与证据，禁止强行标为 `reproducible` |
| 组织方合成试验与全量基准混淆 | 出现 `PMLB` / `author_repo` 等边界词 | 在 `status_reason` 与 `uncertainties` 明确界定仅为包内候选方法验算，非物理实验或全量基准 |
