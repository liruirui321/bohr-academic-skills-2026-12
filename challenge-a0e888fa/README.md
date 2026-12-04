# Scientific Data Cleaning & Quality Audit (`challenge-a0e888fa`)

本 Skill 面向 **科研数据清洗与处理（`challenge-a0e888fa`）**，针对含存储/编码注入故障、数据字典、分指标单位/QC 规则及清洗工单的科研聚合表与原始测量表，提供 **不可变原始快照保留、工单驱动清洗、可逆单位/格式映射、主键去重、禁擅自插补、字段级质量报告 100% 数值核平** 的完整工程方案。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步工单驱动数据清洗与质量核平协议 |
| `README.md` | 无依赖 | 资源清单、快速调用、输入输出契约与异常处理表 |
| `references/cleaning-workorder-playbook.md` | 无依赖 | 缺失/低于检出限/真值0 四分法、主键去重、可逆单位换算与报告核平细则 |
| `references/sentinel-and-unit-rules.json` | 无依赖 | 机器可读缺失哨兵词表、常见科研单位换算因子与存储编码故障模式 |
| `references/config-schema.json` | 无依赖 | 清洗流水线配置 Schema（禁止擅自插补开关、日期目标格式、编码回退顺序） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 清洗快照、变更日志与质量报告输出契约 Schema |
| `scripts/profile_and_clean.py` | Python 3.9+ stdlib | 读取 `/input` 工单/字典/表（CSV/TSV/JSON/SQLite），修复编码与格式故障、按主键去重、执行可逆单位换算并生成清洗表与核平质量报告 |
| `scripts/validate_cleaning_output.py` | Python 3.9+ stdlib | 10 项确定性校验：行数守恒、报告数字与清洗表逐列一致、禁止擅自插补缺失值、单位换算表完备、原文逐字溯源与防伪造检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端数据清洗示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_cleaning_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点工单、字典与编码/存储故障，执行可逆清洗并输出清洗表与核平质量报告
python3 -B /skills/weekly-skill/scripts/profile_and_clean.py \
  --input-dir /input \
  --work-dir /app/work \
  --out-dir /app/output \
  --out /app/work/cleaning_audit.json \
  --md-out /app/work/cleaning_report.md

# 2. 组装 /app/output/result.json 后运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_cleaning_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/cleaning_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 存储编码故障 / UTF-8 BOM / 乱码 | 解码回退至 `gb18030`/`latin-1` 或存在 `\ufeff`/Unicode 负号 | 记录原始编码与修复字节数，输出标准 UTF-8 无 BOM 结果表且不覆盖 `/input` |
| 缺失值 / 低于检出限 / 真值 `0` 混排 | 命中 `-999`/`NA`/`<LOD`/`ND` vs `0` | 严格分四类计入质量报告，**禁止**将缺失/无效值插补为均值或 `0` |
| 近似重复记录（大小写/空格/单位差异） | 规范化主键碰撞（`S-01` vs `s 01`） | 按工单保留优先级保留主记录，被移除行号与理由写入 `deduplication_log` |
| 同列单位混杂或缺失单位 | `mg/L` 与 `ug/mL` 混排或字典缺单位 | 按字典因子无损换算并记录 `unit_conversion_map`；单位不明时保持原值并在 `uncertainties` 标出 |
| 质量报告与清洗表行数/缺失数对不上 | 行数守恒或逐列计数校验失败 | 校验直接拦截，强制由 `profile_and_clean.py` 从最终清洗表重算质量统计 |
