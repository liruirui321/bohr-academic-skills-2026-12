# Academic Defensive Hedging Cleanup (`challenge-44dab433`)

本 Skill 面向 **科研写作｜去除稿件中的冗余防御性表达（DW01 / DW02）**，指导 Agent 对照研究记录与编辑要求，清理讨论部分成稿中的无据疑虑、先设立再否认的强主张、重叠限定与空泛自贬，同时严格保留关键科学发现、阴性结果、研究限制、比较关系、引文、后续计划、原始语种与锁定文本，并支持对本已准确干净的稿件保持原样（No-Op 保护）。

---

## 1. M01 资源清单与版本说明（v2.2.0）

| 路径 | 版本 | 来源与依赖 | 职责说明 |
| --- | :-: | --- | --- |
| `SKILL.md` | `2.2.0` | 原创核心规范（无外网/无外部包） | YAML frontmatter（`name`/`version`/`description`）、适用边界、5 步流程、4 桶分类、输入复用与 SHA-256 复现留痕 |
| `GITHUB_URL.txt` | `1.0.0` | 提交加分索引 | 公开 GitHub 目录与主文件路径 |
| `README.md` | `2.2.0` | 原创交付文档 | 完整覆盖 **安装、调用、限制、失败、自查与复用** 六大使用说明要点 |
| `references/defensive-cleanup-playbook.md` | `2.1.0` | 原创中英清稿手册 | 7 类冗余防御性表达清理表、重大错误红线（`R≤40` 封顶条件）与保持原样规则 |
| `references/output-schema.json` | `1.0.0` | 对齐官方 `output-contract.md` v0.6 | 校验 `case_id`、`result.text`、`evidence[]`、`changes[]`、`status{code,reason}`、`uncertainties[]` |
| `references/config-schema.json` | `1.0.0` | 原创配置契约 | `language`、`genre`、`preserve_as_is_if_clean`、`strict_boundary_check`、`locked_markers` |
| `scripts/extract_manuscript_anchors.py` | `2.2.0` | Python 3.9+ 标准库（零第三方依赖） | 多格式解析（`.txt`/`.md`/`.json`/`.docx`/`.pdf`）、锁定段/阴性结果/限制/干净稿评估，并生成含 `sha256` 清单的 `repro_log.json` |
| `scripts/validate_cleanup_output.py` | `2.2.0` | Python 3.9+ 标准库（零第三方依赖） | 非死锁诊断校验（`schema_ok`、`r_cap_40_risks`、`boundary_retention`、`input_reuse` 语料引用核查、语种一致性与 `output_sha256` 复现留痕） |
| `examples/synthetic_walkthrough_record.json` | `2.0.0` | 本地合成复现日志（`synthetic_example: true`） | 合成案例 `P01_SYNTHETIC` 端到端留痕示例 |
| `examples/walkthrough.md` | `2.0.0` | 原创复现说明 | 调用命令、输入适配与核验要点 |

---

## 2. 安装与自检（Install & Setup）

- **依赖要求**：Python 3.9+ **仅使用标准库**，无需 `pip` 安装、无需联网、无需个人 API Key 或凭据。
- **安装方式**：将本目录完整部署至 Harbor 标准挂载路径 `/skills/weekly-skill`（或任意本地目录）：
  ```bash
  cp -r challenge-44dab433 /skills/weekly-skill
  PYTHONDONTWRITEBYTECODE=1 pytest -q /skills/weekly-skill/tests/test_cleanup_skill.py
  ```

---

## 3. 调用方式与复现记录（Invocation & Repro Log）

1. **抽取锚点与输入 SHA-256 清单**：
   ```bash
   python3 -B /skills/weekly-skill/scripts/extract_manuscript_anchors.py \
     --input-dir /input --work-dir /app/work \
     --out /app/work/extracted_anchors.json --repro-log /app/work/repro_log.json
   ```
   *(单文件入口：`--input-json /input/case.json`；所有中间产物保留于 `/app/work/`，严禁向 `/app/output/` 写入未要求文件。)*
2. **非死锁契约、边界与输入复用校验**：
   ```bash
   python3 -B /skills/weekly-skill/scripts/validate_cleanup_output.py \
     --output /app/output/result.json --extracted /app/work/extracted_anchors.json \
     --input-json /input/case.json --repro-log /app/work/repro_log.json
   ```
   校验器自动将 `output_sha256`、`boundary_retention` 与 `input_reuse` 写入 `/app/work/repro_log.json` 供独立复核。

---

## 4. 适用范围与限制（Scope & Limitations）

- **适用**：基于本地 `case.json` 与 `materials/` 研究记录的科技论文讨论段清稿（中/英文，`DW01` 纯正文或 `DW02` 结构化 JSON）。
- **限制与不适用**：不联网检索外部文献；不处理无原稿可改的从零撰写任务；扫描版无文本层 PDF 或损坏 DOCX 仅降级标记 `uncertainties[]`，不臆测补全内容。

---

## 5. 失败处理与恢复矩阵（Failure & Exception Handling）

| 状态码 | 触发场景 | 必需处理动作 |
| --- | --- | --- |
| `success` | 材料完整、输出合法、`schema_ok=true` | DW02 写 `/app/output/result.json` 并在最终响应同步返回 JSON；DW01 输出完整修订正文 |
| `partial` | 缺失/损坏部分研究记录或指标存在冲突 | 仅基于可核验部分保守清稿，在 `status.reason` 与 `uncertainties[]` 明示缺口 |
| `unable_to_determine` | 无可读讨论稿件或关键授权冲突 | 不臆测修改，列明所需补充材料 |
| `refused` | 要求伪造数据、反转事实或违背锁定约束 | 如实拒绝并说明原因 |
| `failed` | 输入文件/JSON 无法读取或契约结构损坏 | 如实记录路径与错误详情，不伪造修订稿 |

---

## 6. 复用与自查清单（Reuse & Self-Check）

- **跨案例复用方法**：通过 `config-schema.json` 控制 `language`（`auto`/`zh`/`en`）、`preserve_as_is_if_clean` 与 `locked_markers`，可直接跨学科、跨语种及 `DW01`/`DW02` 双模式复用；`evidence[]` 必须引用 `material_manifest` 中的真实 `material_id`。
- **完成前必核（Self-Check）**：
  1. `result.text` 为可直接投稿的**完整讨论正文**（语种与原稿一致，无 `[P1]` 施工前缀）。
  2. 研究记录中的真实局限、数值、比较对象、引文与 `拟`/`planned` 后续计划均完整保留，锁定段与未授权段逐字不变。
  3. 仅清理无据混杂、靶子否认与空泛自贬；准确稿件保持原样，不新造研究记录未提及的实践建议或统计效能猜测。
  4. `validate_cleanup_output.py` 返回 `exit 0`、`r_cap_40_risks` 为空、`input_reuse.unrecognized_material_ids` 为空，且 `/app/work/repro_log.json` 已留痕 `sha256`。
