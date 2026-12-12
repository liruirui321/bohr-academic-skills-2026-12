# Academic AI-Feature Context Judgment (`ai-53cb5f80`, v2.0.0)

本 Skill 面向「科研写作｜语境判别：AI 特征是否构成编辑问题」（`ai-53cb5f80`），在不改写原文、不扩大候选范围的前提下，对 Word（`.docx`）中圈定候选逐项作严格二元判别（`应修改` / `应保留`），并输出可回查原文依据与实体锚定边界保护。

## 1. 目录与 M01/M02 对应

| 路径 | 角色 | 说明 |
| --- | --- | --- |
| `SKILL.md` | M01 本体 | 4 步精简执行流、四闸门抗误杀/抗伪装判别与对称输出契约 |
| `scripts/extract_docx_candidates.py` | M01 提取脚本 | 零依赖 OpenXML 解析正文/表格/高亮/批注，`[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]` 自动发现（跳过空目录与仅 `.DS_Store` 目录），折叠 `candidate_groups` 并抽取 `global_boundary_anchors` |
| `scripts/validate_judgment_output.py` | M01 校验脚本 | 非死锁 8 项校验（对称顶层键、占位符拦截、动态契约、1-to-1 覆盖、严格二元标签、原文引文与锚点核验、防改写红线、边界保护与输出目录洁净检查） |
| `references/` | M01 规范 | `decision-framework.md`、`output-schema.json`、`config-schema.json` |
| `examples/` | M02 复现记录 | `m02_synthetic_run_record.json`、`m02_walkthrough.md`（基于合成 CS 夹具运行，公开包未含 `P01_公开开发案例.docx`） |
| `tests/` | 自动化测试 | `test_context_judgment_skill.py`（纯 `tmp_path` 隔离测试） |

## 2. 依赖与调用

- **依赖**：Python 3.9+ 标准库（零第三方依赖、无需联网）。
- **提取候选**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/extract_docx_candidates.py --out /app/work/extracted_candidates.json
  ```
- **校验输出**（`/app/output/` 仅交付 `result.json`）：
  ```bash
  python3 -B /skills/weekly-skill/scripts/validate_judgment_output.py --out-dir /app/output --analysis-json /app/work/extracted_candidates.json
  ```
- **运行测试**：`PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests`

## 3. 状态机与边界说明

- `success`：`.docx` 解析完整、全部候选 1-to-1 覆盖且校验退出码为 `0`。
- `partial`：部分 `candidate_groups` 锚点缺失或局部上下文缺失，诚实输出可核对项并在 `uncertainties` 列出缺项。
- `cannot_determine` / `failed`：零候选或 `.docx` 缺失/损坏，如实报错、绝不编造。
