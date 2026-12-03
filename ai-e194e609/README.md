# Academic Faithful Rewrite (`ai-e194e609`)

本 Skill 面向「科研写作｜保真改写：AI 特征如何改得更好」（`ai-e194e609`），指导 Agent 在严格保护原文研究事实、数据阈值、引文归属、研究状态（拟开展/待验证/构造示例/已完成）、比较方向与论断边界的前提下，对 Word（`.docx`）原稿中圈定编号段落（`E01`–`E08`/`E09`）作可直接粘贴替换的中英文去 AI 味改写，并输出逐段保真核对表。

---

## 1. 包结构与 M01/M02 对应说明

| 路径 | 角色（M01/M02） | 说明 |
| --- | --- | --- |
| `SKILL.md` | M01（Skill 本体） | 6 步执行流水线、中英双语保真改写规则、`C01E01` 保留例外、重大错误红线与 4 态状态机 |
| `README.md` | M01（使用说明） | 加载路径、零第三方依赖说明、可配置参数、自查清单与复现步骤 |
| `scripts/extract_rewrite_targets.py` | M01（确定性提取脚本 v1.0.0） | 纯 Python 3 标准库解析 `.docx` 正文、表格、高亮与批注，抽取 `E01–E09` 目标、`global_boundary_anchors` 及每段 `fact_anchors`（数字/引文/状态词/比较方向/语种） |
| `scripts/validate_rewrite_output.py` | M01（确定性保真校验脚本 v1.0.0） | 8 项硬校验：契约字段、1-to-1 覆盖、数字/单位保真 diff、引文保真 diff、研究状态防篡改、英汉语言一致、可直接粘贴前缀及 AI 套话残留扫描、保真核对表完整性 |
| `references/rewrite-playbook.md` | M01（中英保真改写手册） | 中文 8 大症状与英文学术 AI 味改法、6 类重大保真错误红线、各体裁保真重点 |
| `references/output-schema.json` | M01（输出契约 Schema） | `/app/output/result.json` JSON Schema |
| `references/config-schema.json` | M01（可复用配置 Schema） | 体裁、语言、作者锁定范围、上下文窗口、保真校验开关 |
| `examples/m02_synthetic_run_record.json` | M02（公开开发运行记录） | 基于合成教育学期刊稿（`E01–E09`）真实运行提取与保真校验脚本生成的完整 JSON 记录 |
| `examples/m02_walkthrough.md` | M02（复现说明） | 复现命令、配置、步骤与异常状态说明 |

> **关于 M02 数据来源的如实说明**：通过 `playground task download --challenge-id ai-e194e609` 拉取的 Wenyon 公开数据集（`paper2arm-task-ai-e194e609-34be03f4@1`）仅包含 `common/task-instruction.txt`、`common/output-requirements.md` 与 `cases/C01..C03/input.json`，未附带 `P01_公开开发案例.docx` 原稿文件。因此本包中的 M02 记录采用明确标记为 `synthetic_example: true` 的合成教育学期刊稿夹具完成真实脚本端到端运行与校验，绝不伪造官方案例内容。

---

## 2. 运行依赖与调用方式

- **Python 版本**：Python 3.9+（**仅使用标准库**，零第三方 pip 依赖，无需联网）。
- **抽取目标段与事实锚点**：
  ```bash
  python3 /skills/weekly-skill/scripts/extract_rewrite_targets.py \
    --input-json /input/case.json \
    --out /app/work/extracted_targets.json
  ```
- **8 项保真与契约校验**：
  ```bash
  python3 /skills/weekly-skill/scripts/validate_rewrite_output.py \
    --output /app/output/result.json \
    --extracted /app/work/extracted_targets.json \
    --input-json /input/case.json
  ```

---

## 3. 可配置参数与状态机

- **可配置项**（`references/config-schema.json`）：`genre`、`language`（`zh`/`en`/`auto`）、`author_scope`、`locked_ranges`、`context_window`、`allow_keep_if_clear`（默认 `true`）、`strict_fact_diff`（默认 `true`）。
- **状态机**：`成功` / `部分完成` / `无法判断` / `失败`；若目标 `.docx` 缺失、损坏或无目标标记，如实报告错误与影响，绝不编造替换文本。
