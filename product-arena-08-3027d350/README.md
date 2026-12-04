# Scientific Literature & PDF Layout Parser (`product-arena-08-3027d350`, Reading 01)

本 Skill 面向 **阅读01｜文献文档解析（`product-arena-08-3027d350`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的版面感知 PDF/文本解析与结构化交付审计流程，围绕 **提得全、排得对、拆得清、核得回** 四大核心指标，解决科研 PDF 解析中的双栏/多栏串栏、页眉页脚混入、跨页续接断裂、表格行列错位、公式特殊字符失真与扫描件盲猜等痛点。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步文献文档解析标准流程与防猜/防串栏红线 |
| `README.md` | 无依赖 | 交付清单、CLI 调用方式、输入输出契约与异常恢复表 |
| `references/pdf-parsing-playbook.md` | 无依赖 | 多栏 X-区间分栏策略、表格网格重建、公式符号保护与扫描件 OCR 决策规则 |
| `references/config-schema.json` | 无依赖 | 解析器配置 Schema（OCR 触发阈值、页眉页脚抑制比例、严格页码溯源） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 与结构化证据定位输出契约 Schema |
| `scripts/inspect_and_parse_pdf.py` | Python 3.9+ stdlib（自动探测 `pdftotext`/`pdfinfo`/`pdftoppm`/`tesseract`） | 盘点输入契约、解析多栏阅读顺序、剥离页眉页脚、抽取章节/表格/公式/题注并保留 `page` + `block_id` + `bbox` |
| `scripts/validate_parse_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：契约字段、页码范围、原文逐字回溯、未读/扫描诚实标记、表格结构与防伪造检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 解析输入目录并生成带页码/区块定位的结构化工作文件
python3 -B /skills/weekly-skill/scripts/inspect_and_parse_pdf.py \
  --input-dir /input \
  --out /app/work/parsed_document.json \
  --md-out /app/work/parsed_document.md

# 2. 若检测到扫描页 (needs_ocr=true) 且镜像已安装 pdftoppm + tesseract，追加 --run-ocr
python3 -B /skills/weekly-skill/scripts/inspect_and_parse_pdf.py \
  --input-dir /input \
  --run-ocr \
  --out /app/work/parsed_document.json \
  --md-out /app/work/parsed_document.md

# 3. 交付 /app/output/result.json 后运行 10 项确定性校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_parse_output.py \
  --case-json /input/case.json \
  --parsed-json /app/work/parsed_document.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 加密 / 权限锁定 PDF | `pdfinfo` 返回 `Encrypted: yes` 或加密流标记 | 标记 `status: "unreadable"` 与 `encrypted_pdf` 原因，不猜测正文；提示人工提供解密副本 |
| 无文字层扫描件 | 单页可见非空白字符 `< 40` (`needs_ocr: true`) | 若已启用 `--run-ocr` 且 `pdftoppm`/`tesseract` 可用则执行 OCR 并标注 `extraction_method: "ocr"`；否则如实标记 `status: "partial"`/`"unreadable"` 及需 OCR 页码 |
| 字体映射乱码 (`CID` / `\ufffd` / PUA) | 区块检测到 `(cid:...)`、`` 或 U+E000–U+F8FF | 保留上下文，将受影响公式/字符记入 `uncertainties` (`symbol_encoding_uncertainty`)，严禁脑补符号 |
| 双栏 / 三栏混排与跨栏标题 | `pdftotext -bbox-layout` 宽度与 X 轴空白沟槽聚类 | 跨栏元素按 Y 轴切分纵向区段，区段内严格按 `(column_index, yMin)` 排序输出 |
| 跨页续表 / 图像型表格 | 表格缺少文本单元格或出现 `Table N (continued)` | 文本表格按 X 轴间隔拆列并校验列数；图像型表格如实标为 `image_only_table`，提示人工核对原页图像 |
| `pdftotext` 缺失环境 | `shutil.which("pdftotext")` 为空 | 自动回退至纯 Python 标准库 PDF 流解码器（支持 `/FlateDecode` 与基础文本操作符），并在 `tools_probed` 如实记录 |
