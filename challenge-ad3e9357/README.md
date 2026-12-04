# Patent & Technical Literature Search / 专利与技术文献检索 (`challenge-ad3e9357`, V2)

本 Skill 面向 **科研检索｜专利与技术文献检索（`challenge-ad3e9357`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的专利号规范化（公开号/授权号/申请号/优先权分离）、IPC/CPC 分类号规范化、局部同族边界界定、法律状态诚实核验、权利要求版本定位、OCR 边界保留与非死锁诊断校验工具链。

---

## 1. 交付文件清单（V2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 双语（CN+EN）4 步专利与技术文献检索工作流 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤与异常恢复表 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |
| `references/patent-search-playbook.md` | 无依赖 | 专利号/种类码口径、简单族 vs 扩展族、法律状态滞后处置、绿/黄/红授权降级方案 |
| `references/patent-number-rules.json` | 无依赖 | US/EP/WO/CN/JP/KR 专利号正则、种类码角色映射与来源授权分级表 |
| `references/config-schema.json` | 无依赖 | 检索引擎配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 输出契约 Schema |
| `scripts/inspect_patent_corpus.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 自动发现输入；分离公开号与授权号、规范化 IPC/CPC、聚类局部观测同族、定位 PDF 权项与 OCR 边界 |
| `scripts/build_patent_output.py` | Python 3.9+ stdlib | 自动组装 `/app/output/result.json` 与 Markdown 报告，动态适配 `case.json` 的全部 `output_contract` 字段 |
| `scripts/validate_patent_output.py` | Python 3.9+ stdlib | 非死锁诊断校验：仅对关键阻断项返回 `exit 1`，其余作为结构化 `warnings` 报告 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json` |
| `tests/test_patent_skill.py` | Python 3.9+ stdlib | Harbor 合规、自动发现/缺 `case.json`、IPC/CPC 与同族规范化、动态契约及 12 项关键/建议校验单测 |

---

## 2. 快速调用步骤（支持自动路径发现）

```bash
# 1. 盘点语料、规范化专利号与 IPC/CPC、识别局部同族与 PDF OCR 边界（< 1s）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_patent_corpus.py \
  --out /app/work/patent_corpus_index.json --md-out /app/work/patent_corpus_summary.md

# 2. 组装 /app/output/result.json 与报告（动态适配 output_contract）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_patent_output.py \
  --out-dir /app/output

# 3. 运行非死锁诊断校验（critical_errors 为空即 exit 0）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_patent_output.py \
  --out-dir /app/output --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 公开号与授权号混用（`A1` vs `B2`） | `kind_code` 角色不匹配 | 分离 `publication` 与 `grant` 角色，禁止将公开号当作已授权专利 |
| 无实时官方登记状态 | 缺少当前查询日官方状态响应 | `current_official_legal_status` 置为 `"unknown"`，记录历史观测日期与来源 |
| 有限语料中的引用/优先权链接 | 仅见局部优先权或引文关系 | 显式标注 `is_exhaustive_family: false` 与 `equal_claim_scope_assumed: false` |
| USPTO 影印件 / WO 合并 OCR 边界 | 单页可读字符 `< 40` 或乱码 | 保留 `ocr_boundary_retained` 于 `uncertainties`，严禁猜写模糊权项 |
| 商业库或受限数据（黄/红区） | `access_tier` 为 `yellow`/`red` | 仅输出授权字段与检索式建议，不绕过付费墙、不展示受限原文 |
