# Results & Discussion Section Writing (`challenge-caca73b2`, Writing 10)

本 Skill 面向 **写作10｜结果与讨论章节写作（`challenge-caca73b2`）**，提供零第三方依赖（Python 3.9+ 标准库）的实验数据汇总、图表口径抽取、Results/Discussion 分离与边界校验工具链，确保 **读得准、分得清、说得住、核得了**。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | YAML frontmatter 与 5 步结果与讨论章节写作执行规范 |
| `README.md` | 无 | 资源说明、CLI 命令与自查清单 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/results-discussion-playbook.md` | 无 | Results vs Discussion 严格边界、趋势/阴性结果写法、因果边界与具体局限规范 |
| `references/config-schema.json` | 无 | 运行配置 Schema |
| `references/output-schema.json` | 无 | `results_section`、`discussion_section`、`deliverable` 与 `output-contract` 输出 Schema |
| `scripts/extract_data_and_figures.py` | Python 3.9+ stdlib | 自动计算 CSV/TSV 均值/SD/范围、抽取图注/误差棒类型/显著与非显著 `P` 值、标出数据缺口 |
| `scripts/build_rd_output.py` | Python 3.9+ stdlib | 生成 `/app/output/result.json` 与 `/app/output/results_and_discussion.md` |
| `scripts/validate_results_discussion.py` | Python 3.9+ stdlib | 10 项确定性校验（数值与 `P` 值回溯、章节越界拦截、阴性结果留存、因果升级防线、具体局限检查） |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成端到端示例 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（`synthetic_example: true`） |
| `tests/test_writing10.py` | Python 3.9+ stdlib | 合规性、正向端到端及 9 项负面拦截单测 |

---

## 2. 运行命令

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_data_and_figures.py \
  --input-dir /input --out /app/work/extracted_data.json --md-out /app/work/extracted_data.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_rd_output.py \
  --case-json /input/case.json --extracted /app/work/extracted_data.json \
  --results-md /app/work/results_section.md --discussion-md /app/work/discussion_section.md \
  --meta /app/work/rd_meta.json --out-dir /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_results_discussion.py \
  --case-json /input/case.json --extracted /app/work/extracted_data.json \
  --out-dir /app/output --report /app/work/validation_report.json
```
