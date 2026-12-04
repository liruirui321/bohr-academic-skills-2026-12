# Academic Paper Writing: Source-Grounded Manuscript Synthesis (`challenge-308a6fdc`)

本 Skill 面向 **写作01｜学术论文写作（`challenge-308a6fdc`）**，提供零第三方依赖（Python 3.9+ 标准库）的研究材料索引、事实与引文三向对齐、契约组装与 10 项确定性保真校验工具链，确保交付 **写得实、引得对、全得起来、改得动** 的可编辑学术文稿。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | YAML frontmatter 与 5 步端到端学术论文写作执行规范 |
| `README.md` | 无 | 交付说明、CLI 命令、异常处理矩阵与自查清单 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/academic-writing-playbook.md` | 无 | 写得实/引得对/全得起来/改得动 4 维操作细则与常见 AI 写作病症拦截表 |
| `references/config-schema.json` | 无 | 运行配置 Schema（语言、体裁、引用样式、严格事实门禁等） |
| `references/output-schema.json` | 无 | 对齐 `output-contract.md` 的结构化输出契约 Schema |
| `scripts/audit_and_index_materials.py` | Python 3.9+ stdlib | 解析 `case.json`/`task.md` 及 `.txt`/`.md`/`.json`/`.csv`/`.tsv`/`.bib`/`.tex`/`.docx`/`.pdf`，构建 `fact_registry` 与冲突缺口清单 |
| `scripts/build_result_contract.py` | Python 3.9+ stdlib | 动态适配 `case.json` 的 `output_contract`，生成 `/app/output/result.json` 与可编辑文稿 |
| `scripts/validate_writing_output.py` | Python 3.9+ stdlib | 10 项确定性校验（数值/单位/样本量、引文与 DOI、图注对齐、因果边界、结构完整性与状态机诚实性） |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成非泄题端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（标明 `synthetic_example: true`） |
| `tests/test_writing01.py` | Python 3.9+ stdlib | 合规性、正向端到端及 9 项负面拦截单测 |

---

## 2. 快速运行命令

```bash
# Step 1: 索引研究材料、文献条目与事实锚点
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_and_index_materials.py \
  --input-dir /input --out /app/work/material_index.json --md-out /app/work/material_index.md

# Step 2: 产出可编辑文稿与元信息后，组装契约输出
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_result_contract.py \
  --case-json /input/case.json --index /app/work/material_index.json \
  --draft /app/work/draft_manuscript.md --meta /app/work/writing_meta.json --out-dir /app/output

# Step 3: 10 项确定性保真校验（exit 0 通过）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_writing_output.py \
  --case-json /input/case.json --index /app/work/material_index.json \
  --out-dir /app/output --report /app/work/validation_report.json
```

---

## 3. 自查清单
1. `deliverable` 为可直接编辑修改的完整学术章节稿（非提纲或写作建议）。
2. 所有数值、单位、样本量 `n`、`P` 值与区间均可在 `material_index.json` 的 `fact_registry` 回查。
3. 所有文内引用与参考文献表条目（作者/年份/期刊/DOI）均来自输入材料，无编造 DOI 或错配引用。
4. 缺失材料、跨文件口径冲突或需作者确认的声明字段均显式列入 `uncertainties` 与 `change_log`。
5. `PYTHONDONTWRITEBYTECODE=1 python3 -B tests/test_writing01.py` 与 `validate_writing_output.py` 均退出码 `0`。
