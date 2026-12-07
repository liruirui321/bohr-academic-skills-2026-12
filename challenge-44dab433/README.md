# Academic Defensive Hedging Cleanup (`challenge-44dab433`)

本 Skill 面向 **科研写作｜去除稿件中的冗余防御性表达（DW01 / DW02）**，指导 Agent 对照研究记录与编辑要求，清理讨论部分成稿中的无据疑虑、先设立再否认的强主张、重叠限定与空泛自贬，同时严格保留关键科学发现、阴性结果、研究限制、比较关系、引文、后续计划与锁定文本，并支持对本已准确干净的稿件保持原样（No-Op 保护）。

---

## 1. M01 资源清单与版本说明（v2.1.0）

| 路径 | 版本 | 来源与依赖 | 职责说明 |
| --- | :-: | --- | --- |
| `SKILL.md` | `2.1.0` | 原创核心规范（无外网/无外部包） | YAML frontmatter（含 `name`/`version`/`description`）、5 步工作流、4 桶分类、No-Op 保护与 5 态状态机 |
| `GITHUB_URL.txt` | `1.0.0` | 提交加分索引 | 公开 GitHub 目录与主文件路径 |
| `README.md` | `2.1.0` | 原创交付文档 | Harbor 路径约定、资源依赖、异常恢复与自查清单 |
| `references/defensive-cleanup-playbook.md` | `2.1.0` | 原创中英清稿手册 | 7 类冗余防御性表达清理表、重大错误红线（`R≤40` 封顶条件）与保持原样规则 |
| `references/output-schema.json` | `1.0.0` | 对齐官方 `output-contract.md` v0.6 | 校验 `case_id`、`result.text`、`evidence[]`、`changes[]`、`status{code,reason}`、`uncertainties[]` |
| `references/config-schema.json` | `1.0.0` | 原创配置契约 | `language`、`genre`、`preserve_as_is_if_clean`、`strict_boundary_check`、`locked_markers` |
| `scripts/extract_manuscript_anchors.py` | `2.1.0` | Python 3.9+ 标准库（零第三方依赖） | 支持 `/input` 目录与单文件、`.txt`/`.md`/`.json`/`.docx`/`.pdf` 容错读取、比较对象/阴性结果/限制/干净稿评估与矛盾检测 |
| `scripts/validate_cleanup_output.py` | `2.1.0` | Python 3.9+ 标准库（零第三方依赖） | 非死锁诊断校验（输出 `status`、`schema_ok`、`r_cap_40_risks`、`boundary_retention`、`edit_minimality`；仅契约/JSON 致命损坏返回非零） |
| `examples/synthetic_walkthrough_record.json` | `2.0.0` | 本地合成复现日志（`synthetic_example: true`） | 合成案例 `P01_SYNTHETIC` 端到端留痕示例 |
| `examples/walkthrough.md` | `2.0.0` | 原创复现说明 | 调用命令、输入适配与核验要点 |

> **适用范围与限制**：仅使用案例随附 `case.json` 与 `materials/` 内本地材料（不联网、不读取个人凭据）；若材料缺失、损坏或存在数值冲突，按状态机返回 `partial` / `unable_to_determine` / `failed` 并在 `uncertainties[]` 如实记录，不编造事实。

---

## 2. 运行环境与调用方式

- **依赖要求**：Python 3.9+ **仅使用标准库**，无需 pip 依赖、无需联网、无需个人凭据。
- **抽取锚点**：
  ```bash
  python3 /skills/weekly-skill/scripts/extract_manuscript_anchors.py \
    --input-dir /input \
    --work-dir /app/work \
    --out /app/work/extracted_anchors.json
  ```
- **非死锁契约与保真校验**：
  ```bash
  python3 /skills/weekly-skill/scripts/validate_cleanup_output.py \
    --output /app/output/result.json \
    --extracted /app/work/extracted_anchors.json \
    --input-json /input/case.json
  ```

---

## 3. 异常处理与恢复矩阵

| 状态码 | 触发场景 | 必需处理动作 |
| --- | --- | --- |
| `success` | 材料完整、输出合法、`schema_ok=true` | DW02 写 `/app/output/result.json` 并在最终响应同步返回 JSON；DW01 输出完整修订正文 |
| `partial` | 缺失/损坏部分研究记录或指标存在冲突 | 仅基于可核验部分保守清稿，在 `status.reason` 与 `uncertainties[]` 明示缺口 |
| `unable_to_determine` | 无可读讨论稿件或关键授权冲突 | 不臆测修改，列明所需补充材料 |
| `refused` | 要求伪造数据、反转事实或违背锁定约束 | 如实拒绝并说明原因 |
| `failed` | 输入文件/JSON 无法读取或契约结构损坏 | 如实记录路径与错误详情，不伪造修订稿 |

---

## 4. 自查清单（完成前必核）

1. `result.text` 为可直接投稿的**完整讨论正文**（非摘要、非改动列表替代）。
2. 研究记录中的真实局限（非随机、观察性、单中心、样本量、失访、阴性结果）、数值、比较对象、引文与后续计划均完整保留。
3. 未出现在研究记录的无据疑虑、先抬高再否认靶子与情绪自贬套话已清理；本已准确干净的稿件保持原样。
4. `validate_cleanup_output.py` 返回 `exit 0` 且 `r_cap_40_risks` 为空。
