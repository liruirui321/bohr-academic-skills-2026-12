# Academic Discussion Draft Hygiene (`challenge-b54a152b`, DW01)

本 Skill 面向 **科研写作｜讨论起草中的冗余防御性表达预防（`challenge-b54a152b`，DW01）**，指导 Agent 直接基于研究记录（`evidence.json` / `evidence.md`）与讨论提纲（`outline.md`），在**起草阶段**就严格区分「已证实研究事实」「提纲中的待核实问题」「明确设计边界」与「后续计划」，写出结论清楚、定量严谨、零无据疑虑且符合字数与文体要求的完整讨论正文。

---

## 1. M01 资源清单与版本说明（v1.0.0）

| 路径 | 版本 | 来源与依赖 | 职责说明 |
| --- | :-: | --- | --- |
| `SKILL.md` | `1.0.0` | 原创核心规范（无外网/无外部包） | YAML frontmatter、6 步起草与隔离流程、4 项保真护栏与自然正文交付规范 |
| `README.md` | `1.0.0` | 原创交付文档 | Harbor 路径约定、契约说明、依赖说明、自查清单与复用指南 |
| `references/drafting-playbook.md` | `1.0.0` | 原创中英双语起草手册 | 提纲三态隔离表、定量点估计/区间/功效/放大边界保护规则与防御套话预防对照 |
| `references/output-schema.json` | `1.0.0` | 对齐 `output-requirements.md` v0.10 | 定义 `/app/work/validation.json` 中间自检格式与纯文本主响应约定 |
| `references/config-schema.json` | `1.0.0` | 原创配置契约 | 字数范围、语种、提纲未核实问题严格隔离开关等 |
| `scripts/extract_draft_inputs.py` | `1.0.0` | Python 3.9+ 标准库（零第三方依赖） | 解析 `evidence.json`/`evidence.md`/`outline.md`，抽取点估计、区间、阴性结果、功效范围、放大边界、设计局限及提纲待核实问句 |
| `scripts/validate_draft_output.py` | `1.0.0` | Python 3.9+ 标准库（零第三方依赖） | 8 项自然正文校验：禁 JSON/表格/自评污染、字数区间、定量点估计与区间留存、阴性/局限留存、待核实问题防晋升为缺陷、防多余防御套话 |
| `examples/synthetic_walkthrough_record.json` | `1.0.0` | 合成复现日志（`synthetic_example: true`） | 基于 `v1.0.0` 抽取与校验脚本实测运行的端到端记录 |
| `examples/walkthrough.md` | `1.0.0` | 原创复现说明 | 命令、参数与自检要点说明 |

---

## 2. 运行方式与路径约定

- **环境要求**：Python 3.9+ **仅使用标准库**，无需第三方包、无需联网、不依赖个人凭据。
- **Harbor 交付重要提醒**：依据 `common/output-requirements.md` v0.10，本题为 **`output_mode: "natural_text"`**：最终主响应只交付完整论文讨论正文（**不得**包裹 JSON、不得附带字数汇报、修改表或自评表）；所有中间抽取与校验产物留在 `/app/work/`。
- **抽取与划分提纲**：
  ```bash
  python3 /skills/weekly-skill/scripts/extract_draft_inputs.py \
    --input-json /input/input.json \
    --out /app/work/extracted_draft_inputs.json
  ```
- **8 项正文与边界校验**：
  ```bash
  python3 /skills/weekly-skill/scripts/validate_draft_output.py \
    --draft /app/work/draft_discussion.txt \
    --extracted /app/work/extracted_draft_inputs.json \
    --input-json /input/input.json
  ```

---

## 3. 自查清单
1. 主响应是**干净、连续的学术讨论正文**，不含 JSON、`[P1]`、字数统计、改动清单或来源表。
2. `evidence.json` / `evidence.md` 中的核心比较、点估计、置信/误差区间、阴性结果、统计功效针对的效应范围、机制已证实/未证实边界、放大验证范围与非随机设计限制全部保留且无篡改。
3. `outline.md` 中带「待核实」「是否」「或许」的未核实问题**没有**被写成研究已经存在的缺陷，也没有插入研究记录未提及的泛化混杂猜测。
4. 字数处于任务要求的编辑目标范围内，结构自然衔接后续工作。
