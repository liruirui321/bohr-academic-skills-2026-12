# Reading Annotation & Knowledge Distiller (`challenge-c050aaed`)

本 Skill 面向 **科研资料管理｜阅读批注与知识沉淀（`challenge-c050aaed`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多载体批注抽取（JSON/CSV/MD/XFDF/PDF）、页码与坐标锚点保护、颜色与批注类型语义保留、跨版本批注隔离、结构化笔记回链、可解释知识关联（禁止纯关键词重合连边）及多维检索索引校验流程。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步批注抽取、笔记结构化、知识关联与检索入库协议 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/annotation-distillation-playbook.md` | 无依赖 | 锚点对齐、颜色/类型保留、跨版本批注隔离与防过度关联规则 |
| `references/annotation-and-link-taxonomy.json` | 无依赖 | 机器可读批注类型、笔记结构字段、有向关联谓词与不确定性分类表 |
| `references/config-schema.json` | 无依赖 | 批注抽取与关联器配置 Schema（OCR 置信度阈值、颜色语义保护等） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 批注、结构化笔记、知识连边与检索索引 Schema |
| `scripts/extract_and_link_annotations.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 盘点文件哈希与版本、抽取保留锚点/类型的批注、检测重复/低置信 OCR 并生成检索索引 |
| `scripts/validate_annotation_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：锚点页码合法性、类型颜色保留、笔记回链守恒、连边可解释性与逐字回溯检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_annotation_skill.py` | Python 3.9+ stdlib | 单元测试 + 9 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点文献版本与哈希、抽取保留锚点与颜色语义的批注并生成初始索引
python3 -B /skills/weekly-skill/scripts/extract_and_link_annotations.py \
  --input-dir /input \
  --out /app/work/annotation_bundle.json \
  --md-out /app/work/annotation_report.md

# 2. 完成结构化笔记整理与可解释知识关联，写入 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_annotation_output.py \
  --case-json /input/case.json \
  --bundle-json /app/work/annotation_bundle.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 加密或权限受限 PDF | `read_status=encrypted`/`unreadable_permission` | 停止猜测正文，记录受限文件名至 `uncertainties[]`，提示提供解密副本 |
| 扫描件无文本层或 OCR 置信度低 | `needs_ocr=true` 或 `ocr_confidence < 0.75` | 标注 `low_ocr_confidence` 与受影响批注 ID，禁止对模糊手写批注脑补内容 |
| 同一文献多版本与重复副本并存 | `sha256_prefix` 重复或 `v1`/`v2` 并存 | 同哈希去重并保留路径别名；跨版本按 `version_tag` 隔离批注，防止页码锚点漂移 |
| 批注颜色/类型混为一类 | 所有记录退化为单一默认类型 | 校验器强制保留 `annotation_type` 与 `color_or_tag` 原始语义映射 |
| 仅凭术语重合建立知识连边 | `link_rationale` 为空或仅为 `"shared keyword"` | 校验器拒绝空洞关联，要求写明具体科学关系与原文支撑片段 |
