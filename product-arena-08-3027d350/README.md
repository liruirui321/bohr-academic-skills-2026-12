# Scientific PDF Layout Parser (`product-arena-08-3027d350`, Reading 01 — V2)

面向 **阅读01｜文献文档解析** 的多后端科研 PDF 版面与结构解析 Skill：支持 `PyMuPDF`、`pdfplumber`、`pdftotext -bbox-layout`、`pypdf` 与纯标准库流解析四级后端自动降级，在单次命令（`<2s`）内重建多栏阅读顺序、字号驱动章节层级、合并单元格表格、图注脚注、公式上下标与编码异常，并保留逐字原文页码/区块定位。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步双语协议、`/app/output/result.json` 与 `output_contract` 交付规范、防死锁红线 |
| `README.md` | 无依赖 | 使用说明、多后端优先级、CLI 参数与异常处理表 |
| `references/pdf-parsing-playbook.md` | 无依赖 | 多栏 X-投影分栏、合并表格重建、上下标与编码异常、OCR 边界策略 |
| `references/config-schema.json` | 无依赖 | 解析配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 兼容契约 Schema（支持 `answered`/`claims` 与 `evidence`） |
| `scripts/inspect_and_parse_pdf.py` | Python 3.9+（可选 `PyMuPDF`/`pdfplumber`/`pdftotext`/`pypdf`，自带纯 stdlib 兜底） | 自动发现 `/input` / `/app/input` / `./input` / `cwd`（可无 `case.json`），一键输出 `parsed_document.json` 与 `parsed_document.md` |
| `scripts/validate_parse_output.py` | Python 3.9+ stdlib | 防死锁校验器：仅在缺失/非法 JSON、空交付、错误 `case_id`、占位符时 `exit 1`，其余样式与溯源建议输出到 `warnings` 并 `exit 0` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 合成双栏论文端到端解析示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式示意） |
| `tests/test_pdf_parser_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试、负向对抗测试、无 `case.json` 自动发现与 Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速开始（Quick Start）

```bash
# 1. 自动发现输入并解析 PDF / 文档（输出至 /app/work/parsed_document.{json,md}）
python3 -B /skills/weekly-skill/scripts/inspect_and_parse_pdf.py

# 2. 按任务要求交付 /app/output/result.json 后运行防死锁验收
python3 -B /skills/weekly-skill/scripts/validate_parse_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界策略

| 异常情形 | 识别信号 | 处置方式 |
| --- | --- | --- |
| 无 `case.json` 或非标准输入目录 | 未传入 `--input-dir` | 自动依次探测 `/input`、`/app/input`、`./input`、`.`；缺失 `case.json` 时平稳降级 |
| 加密 PDF | `encrypted: true` | 在 `uncertainties` 标注 `encrypted_pdf`，设 `status: "partial"` 或 `"input_error"` |
| 扫描件/无文字层页面 | `unreadable_pages` 非空 | 有 `pdftoppm+tesseract` 时支持 `--run-ocr`，否则诚实标为 `ocr_required` |
| 乱码字体 / CID / PUA | `has_encoding_anomaly: true` | 保留原位并写入 `symbol_encoding_uncertainty`，绝不凭空猜测补字 |
| 图片型表格或跨页续表 | `image_only_table` / `merged_cell_warning` | 如实标出不可解析表或合并单元格警告，保留 `continues_table_num` |
