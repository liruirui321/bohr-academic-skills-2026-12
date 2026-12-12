# Academic Faithful Rewrite (`ai-e194e609`, v2.0.0)

本 Skill 面向「科研写作｜保真改写：AI 特征如何改得更好」（`ai-e194e609`），指导 Agent 在严格保护研究事实、数值单位、引文归属、`[LOCKED]` 锁定文本、研究状态（拟开展/待验证/构造示例/自述 vs 已完成）、比较方向与限定副词的前提下，对 Word（`.docx`）中圈定编号段落（`E01`–`E08`/`E09`）输出可直接替换的去 AI 味成稿与保真核对表。

## 1. 目录与 M01/M02 对应

| 路径 | 角色 | 说明 |
| --- | --- | --- |
| `SKILL.md` | M01 本体 | 4 步精简流水线、中英双语保真规则、`C01E01` 保留例外、重大错误红线与对称输出契约 |
| `scripts/extract_rewrite_targets.py` | M01 提取脚本 | 零依赖 OpenXML 解析 `E01–E09` 目标、`[explicit, case_json.parent, /input, /app/input, ./input, ./materials, .]` 自动发现（跳过空目录与仅 `.DS_Store` 目录），提取 `locked_spans`、`global_boundary_anchors` 与每段 `fact_anchors` |
| `scripts/validate_rewrite_output.py` | M01 校验脚本 | 非死锁保真与契约校验（对称顶层键、占位符拦截、1-to-1 覆盖、数字/引文/`[LOCKED]` 保真 diff、研究状态防升级、语种一致、限定副词保护、可直接粘贴前缀与 AI 套话扫描、输出目录洁净检查） |
| `references/` | M01 规范 | `rewrite-playbook.md`、`output-schema.json`、`config-schema.json` |
| `examples/` | M02 复现记录 | `m02_synthetic_run_record.json`、`m02_walkthrough.md`（基于合成教育学期刊稿夹具，公开包未含 `P01_公开开发案例.docx`） |
| `tests/` | 自动化测试 | `test_faithful_rewrite_skill.py`（纯 `tmp_path` 隔离测试） |

## 2. 依赖与调用

- **依赖**：Python 3.9+ 标准库（零第三方依赖、无需联网）。
- **提取目标与事实锚点**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/extract_rewrite_targets.py --out /app/work/extracted_targets.json
  ```
- **保真与契约校验**（`/app/output/` 仅交付 `result.json`）：
  ```bash
  python3 -B /skills/weekly-skill/scripts/validate_rewrite_output.py --out-dir /app/output --analysis-json /app/work/extracted_targets.json
  ```
- **运行测试**：`PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests`

## 3. 状态机与边界说明

- `success`：`.docx` 解析完整、全部 `E01–E08/E09` 目标 1-to-1 覆盖且校验退出码为 `0`。
- `partial`：预期目标数量未全或局部上下文缺失，诚实交付可核对项并在 `uncertainties` 标明缺项。
- `cannot_determine` / `failed`：零目标或 `.docx` 缺失/损坏，如实报错、绝不编造。
