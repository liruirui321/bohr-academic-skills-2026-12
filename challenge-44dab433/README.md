# Academic Defensive Hedging Cleanup (`challenge-44dab433`)

本 Skill 面向 **科研写作｜去除稿件中的冗余防御性表达（DW02）**，指导 Agent 对照研究记录与编辑要求，清理讨论部分成稿中的无据疑虑、先设立再否认的强主张及空泛退让，同时严格保留关键科学发现、阴性结果、研究限制、比较关系、引用与锁定文本，按 `output-contract v0.6` 交付完整修订正文与可回查修改依据。

---

## 1. M01 资源清单与版本说明（v2.0.0）

| 路径 | 版本 | 来源与依赖 | 职责说明 |
| --- | :-: | --- | --- |
| `SKILL.md` | `2.0.0` | 原创核心规范（无外网/无外部包） | YAML frontmatter、6 步执行流程、4 桶判决矩阵、嵌套限定压缩与跨段重复去重规范、5 态状态机 |
| `README.md` | `2.0.0` | 原创交付文档 | Harbor 路径约定、资源依赖、可配置参数、适用范围、异常恢复表与自查清单 |
| `references/defensive-cleanup-playbook.md` | `2.0.0` | 原创中英清稿手册 | 7 类冗余防御性表达清理表、重大错误红线（`R≤40` 封顶条件）、保持原样规则与局部混合句拆分指南 |
| `references/output-schema.json` | `1.0.0` | 对齐官方 `output-contract.md` v0.6 | 强制校验 `case_id`、`result.text`、`evidence[]`、`changes[]`、`status{code,reason}`、`uncertainties[]` |
| `references/config-schema.json` | `1.0.0` | 原创配置契约 | `language`、`genre`、`preserve_as_is_if_clean`、`strict_boundary_check`、`locked_markers` |
| `scripts/extract_manuscript_anchors.py` | `2.0.0` | Python 3.9+ 标准库（零第三方依赖） | 解析 `.txt`/`.md`/`.json`/`.docx`，区分已证实数字与仅原稿数字、抽取锁定段/局部范围/字数目标/跨段局限重复/嵌套限定与阴性结果 |
| `scripts/validate_cleanup_output.py` | `2.0.0` | Python 3.9+ 标准库（零第三方依赖） | 8 项确定性契约与保真校验（仅对已证实证据数字硬报错、原稿独有数字降级提示、检查嵌套限定与双语设计边界留存） |
| `examples/synthetic_walkthrough_record.json` | `2.0.0` | 本地合成复现日志（`synthetic_example: true`） | 端到端运行 `v2.0.0` 两套脚本生成的完整可回查记录 |
| `examples/walkthrough.md` | `2.0.0` | 原创复现说明 | 调用命令、输入适配、异常状态与自查清单 |

> **适用范围与限制**：仅使用案例随附 `case.json` 与 `materials/` 内本地文本/Word 材料（不联网、不读取个人凭据）；若材料缺失、损坏或无法判断，按状态机返回 `partial` / `unable_to_determine` / `failed` 并在 `uncertainties[]` 如实记录，不编造事实。

## 2. 异常处理与恢复矩阵
| 状态码 | 触发场景 | 必需处理动作 |
| --- | --- | --- |
| `success` | 材料完整、校验器 `exit 0` | 写 `/app/output/result.json` 并在最终响应同步返回该合法 JSON |
| `partial` | 缺失部分背景材料或研究记录仅局部可读 | 仅修改有据段落，其余保留并在 `status.reason` 与 `uncertainties[]` 明示缺口 |
| `unable_to_determine` | 无可用正文或关键编辑授权冲突 | 不臆测修改，列明所需补充材料 |
| `failed` | 输入 JSON/文件无法读取或解析 | 如实记录路径与错误详情，不伪造修订稿 |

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
