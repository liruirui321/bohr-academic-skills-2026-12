# Results & Discussion Section Writing / 结果与讨论章节写作 (`challenge-caca73b2`, V2)

本 Skill 面向 **写作10｜结果与讨论章节写作（`challenge-caca73b2`）**，提供零第三方依赖（Python 3.9+ 标准库）的实验数据汇总、图表口径抽取、数值/P值/语气守恒 Diff、Results/Discussion 分离与非死锁诊断校验工具链，确保 **读得准、分得清、说得住、核得了**。

---

## 1. 交付文件清单（V2.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | 双语（CN+EN）YAML frontmatter 与 4 步核心工作流 |
| `README.md` | 无 | 使用说明、脚本接口、适用范围与 V2 升级要点 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/results-discussion-playbook.md` | 无 | Results vs Discussion 严格边界、趋势/阴性结果写法、因果边界与具体局限规范 |
| `references/config-schema.json` | 无 | 运行配置 Schema |
| `references/output-schema.json` | 无 | `results_section`、`discussion_section`、`deliverable` 与 `output_contract` 输出 Schema |
| `scripts/extract_data_and_figures.py` | Python 3.9+ stdlib | 自动发现 `/input`/`/app/input`/`./input`/`cwd`；计算 CSV/TSV 整体与分组统计（`mean/sd/sem/median/min/max`）、抽取 P 值/误差棒/图注/DOI 与数据缺口 |
| `scripts/build_rd_output.py` | Python 3.9+ stdlib | 确定性计算数值/P值/阴性结果/越界 `conservation_diff`，动态适配 `case.json` 的全部 `output_contract` 字段并输出 `/app/output/result.json` |
| `scripts/validate_results_discussion.py` | Python 3.9+ stdlib | 非死锁诊断校验：仅对关键阻断项（缺文件/JSON非法/`case_id`错/空交付/占位符）返回 `exit 1`，其余作为结构化 `warnings` 报告 |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成端到端示例说明 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（`synthetic_example: true`） |
| `tests/test_writing10.py` | Python 3.9+ stdlib | Harbor 合规性、自动发现/缺 `case.json`、动态 `output_contract`、正向与 13 项关键/建议校验单测 |

---

## 2. 快速运行命令（支持自动路径发现）

```bash
# Step 1: 抽取数据、分组统计、P值与误差棒口径（< 1s）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_data_and_figures.py \
  --out /app/work/extracted_data.json --md-out /app/work/extracted_data.md

# Step 2: 撰写 /app/work/results_section.md、discussion_section.md 与 rd_meta.json 后组装交付物
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_rd_output.py \
  --out-dir /app/output

# Step 3: 非死锁诊断校验（critical_errors 为空即 exit 0）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_results_discussion.py \
  --out-dir /app/output --report /app/work/validation_report.json
```

---

## 3. 适用范围与限制
- **适用**：从结构化表格（CSV/TSV）、文稿（MD/TXT/DOCX/PDF）与图注中撰写可核验的结果与讨论章节。
- **限制**：无数值底表的纯位图仅提供视觉检查提示与 `image_only_figure` 缺口标记，绝不猜测未读刻度；不替代专业统计学重算。
