# Patent & Technical Literature Search (`challenge-ad3e9357`)

本 Skill 面向 **科研检索｜专利与技术文献检索（`challenge-ad3e9357`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的专利号规范化、同族边界界定、法律状态诚实核验、权利要求版本定位、科技文献协同检索与绿/黄/红授权分级交付流程。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步专利与技术文献检索协议与防越界/防伪造红线 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/patent-search-playbook.md` | 无依赖 | 专利号/种类码口径、简单族 vs 扩展族、法律状态滞后处置、绿/黄/红授权降级方案 |
| `references/patent-number-rules.json` | 无依赖 | US/EP/WO/CN/JP/KR 专利号正则、种类码角色映射与来源授权分级表 |
| `references/config-schema.json` | 无依赖 | 检索引擎配置 Schema（严格同族边界、未知法律状态默认策略、OCR 阈值） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 专利族、权利要求版本与法律状态输出契约 Schema |
| `scripts/inspect_patent_corpus.py` | Python 3.9+ stdlib（自动探测 `pdftotext`/`pdfinfo`） | 盘点 `/input` 有限专利库、USPTO 影印件、WO 合并 OCR 边界与对比科技论文，规范化专利号并定位权利要求版本 |
| `scripts/validate_patent_output.py` | Python 3.9+ stdlib | 10 项确定性校验：号码角色分离、法律状态诚实声明、非穷举同族/非等同权项边界、禁止 FTO/侵权结论、OCR 边界保留与逐字溯源 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_patent_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点本地专利语料、USPTO 影印件与科技文献，规范化专利号并识别 OCR 边界
python3 -B /skills/weekly-skill/scripts/inspect_patent_corpus.py \
  --input-dir /input \
  --out /app/work/patent_corpus_index.json \
  --md-out /app/work/patent_corpus_summary.md

# 2. 基于 patent_corpus_index.json 完成专利族、权利要求版本与主题文献检索，输出 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_patent_output.py \
  --case-json /input/case.json \
  --corpus-index /app/work/patent_corpus_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 公开号与授权号混用（`A1` vs `B2`） | `kind_code` 角色不匹配 | 按 `patent-number-rules.json` 分离 `publication` 与 `grant` 角色，禁止将公开号当作已授权专利 |
| 无实时官方登记状态 | 缺少当前查询日官方状态响应 | `current_official_legal_status` 置为 `"unknown"`，记录历史观测日期与滞后风险，提示人工查官方库 |
| 有限语料中的引用/优先权链接 | 仅见局部优先权或引文关系 | 显式标注 `is_exhaustive_family: false` 与 `equal_claim_scope_assumed: false` |
| USPTO 影印件 / WO 合并文档 OCR 边界 | 单页可读字符 `< 40` 或合并 OCR 乱码 | 保留 `ocr_boundary_retained` 于 `uncertainties`，严禁猜写模糊权利要求文本 |
| 商业库或受限数据（黄/红区） | `access_tier` 为 `yellow`/`red` | 执行能力降级：仅输出授权字段与检索式建议，不绕过付费墙、不展示受限原文 |
