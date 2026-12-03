# Academic Defensive Hedging Cleanup (`challenge-44dab433`)

本 Skill 面向 **科研写作｜去除稿件中的冗余防御性表达（DW02）**，指导 Agent 对照研究记录与编辑要求，清理讨论部分成稿中的无据疑虑、先设立再否认的强主张及空泛退让，同时严格保留关键科学发现、阴性结果、研究限制、比较关系、引用与锁定文本，按 `output-contract v0.6` 交付完整修订正文与可回查修改依据。

---

## 1. 文件结构与 M01 说明

| 路径 | 职责 | 说明 |
| --- | --- | --- |
| `SKILL.md` | Skill 入口 | YAML frontmatter、6 步执行流程、4 桶分类判决矩阵与 5 态状态机 |
| `README.md` | 使用说明 | Harbor 路径约定、零第三方依赖说明、可配置参数与复现核验清单 |
| `references/defensive-cleanup-playbook.md` | 中英双语清稿手册 | 多余防御性表达 vs 必要科学限定的判别标准、红线规则（`R≤40` 封顶条件）与典型改写对照 |
| `references/output-schema.json` | 输出契约 Schema | 严格对齐官方 `output-contract.md` v0.6（`result.text`、`evidence[]`、`changes[]`、`status{code,reason}`、`uncertainties[]`） |
| `references/config-schema.json` | 可复用配置 Schema | 语言、学科体裁、原文保留阈值、严格边界DIFF、锁定段标记等配置项 |
| `scripts/extract_manuscript_anchors.py` | 确定性证据与锚点抽取器（v1.0.0） | 纯 Python 3 标准库解析 `.txt`/`.md`/`.json`/`.docx`，抽取数字、阴性结果、设计局限、后续建议、引文、锁定范围及候选防御性表达 |
| `scripts/validate_cleanup_output.py` | 确定性 8 项保真与契约校验器（v1.0.0） | 校验契约结构、完整正文长度、`evidence[]`/`changes[]` 可追溯性、数字/引文/阴性结果/真实局限留存、锁定段零篡改与因果防升级 |
| `examples/synthetic_walkthrough_record.json` | 合成端到端运行记录 | 明确标记 `synthetic_example: true`，真实运行两套脚本校验通过 |
| `examples/walkthrough.md` | 复现与使用说明 | 调用命令、输入适配、异常状态与自查清单 |

---

## 2. 运行环境与调用方式

- **依赖要求**：Python 3.9+ **仅使用标准库**，无需 pip 依赖、无需联网、无需个人 API Key。
- **抽取锚点**：
  ```bash
  python3 /skills/weekly-skill/scripts/extract_manuscript_anchors.py \
    --input-json /input/case.json \
    --out /app/work/extracted_anchors.json
  ```
- **8 项保真与契约校验**：
  ```bash
  python3 /skills/weekly-skill/scripts/validate_cleanup_output.py \
    --output /app/output/result.json \
    --extracted /app/work/extracted_anchors.json \
    --input-json /input/case.json
  ```

---

## 3. 自查清单（提交/完成前必核）
1. `result.text` 为可直接用于投稿讨论的**完整修订正文**（非摘要、非修改清单替代）。
2. 所有出现在 `evidence.md` 的真实局限（非随机、观察性、单中心、样本量、阴性子组等）、数字、比较方向、引文与后续建议无一丢失。
3. 所有未出现于研究记录的无据疑虑、先抬高再自相矛盾的否认、空泛自贬套话均已清理或压缩。
4. 对照研究记录确认已经合适准确的段落保持原样，不为了凑修改字数硬改。
5. `evidence`、`changes`、`status`、`uncertainties` 字段结构严格符合 `output-contract.md` v0.6，校验脚本退出码为 `0`。
