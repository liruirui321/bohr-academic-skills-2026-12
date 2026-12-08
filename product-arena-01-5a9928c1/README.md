# Scientific Literature Translator & Auditor (`product-arena-01-5a9928c1`, Reading 03 — V2)

面向 **阅读03｜文献翻译** 的术语锁定与双语质量核验 Skill：支持 PDF（`PyMuPDF`/`pdftotext -bbox-layout`/`pypdf`/stdlib）、`material.json`、JATS XML、DOCX 与 Markdown 自动发现与语义分段，并提供单次调用（`<0.5s`、零超时风险）的 **双语质检器 `audit_bilingual_draft.py`**，自动拦截术语漂移、漏译从句、反转比较（高/低、`<`/`>`）、极性丢失与数值单位错漏，同时采用防死锁校验器消除 `evaluation_error`。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步双语协议、`/app/output/result.json` 与 `output_contract` 交付规范、防死锁红线 |
| `README.md` | 无依赖 | 文件清单、CLI 命令、输出字段与异常处置表 |
| `references/translation-playbook.md` | 无依赖 | 术语锁定、从句与比较极性核验、跨文档格式处理规则 |
| `references/config-schema.json` | 无依赖 | 翻译配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 输出 Schema（兼容 `success`/`answered`/`claims` 与 `evidence`） |
| `scripts/prepare_translation_workorder.py` | Python 3.9+（可选 `PyMuPDF`/`pdftotext`/`pypdf`） | 自动探测输入目录（可无 `case.json`），结构化分段（修复 V1 `material.json` 整包字符串化缺陷），抽取术语与受保护符号 |
| `scripts/audit_bilingual_draft.py` | Python 3.9+ stdlib | 单次快速（`<0.5s`）双语质检：术语一致率、数值/单位/引用/公式锁定、漏译从句检测、反转比较/否定极性检测与学术语体检查 |
| `scripts/validate_translation_output.py` | Python 3.9+ stdlib | 防死锁验收器：仅在缺失/非法 JSON、空交付、错误 `case_id`、占位符时 `exit 1`，其余质检建议输出到 `warnings` 并 `exit 0` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 合成英文论文摘要双语对照翻译与质检示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例 `result.json`（仅作格式示意） |
| `tests/test_translation_skill.py` | Python 3.9+ stdlib (`unittest`) | 单元测试、反转比较/漏句/术语漂移负例、无 `case.json` 自动发现与 Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速开始（Quick Start）

```bash
# 1. 自动发现输入并生成翻译工作单与术语表
python3 -B /skills/weekly-skill/scripts/prepare_translation_workorder.py

# 2. 完成翻译并写入 /app/output/result.json 后，运行快速双语质检（<0.5s）
python3 -B /skills/weekly-skill/scripts/audit_bilingual_draft.py \
  --result-json /app/output/result.json \
  --workorder-json /app/work/translation_workorder.json

# 3. 运行防死锁最终校验
python3 -B /skills/weekly-skill/scripts/validate_translation_output.py \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
