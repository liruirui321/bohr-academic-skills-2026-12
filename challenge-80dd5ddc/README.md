# Research Knowledge-Base QA & Provenance Verifier (`challenge-80dd5ddc` — v2.0.0)

本 Skill 面向 **科研资料管理｜科研知识库问答（`challenge-80dd5ddc`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的跨目录多格式知识库盘点、SHA-256 去重与别名等价映射、多版本数值/论断差异比对、**中英文双语 BM25（CJK unigram+bigram + ASCII）** 片段检索、逐句带版本回链问答与缺证诚实拒答校验流程。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步中英双语科研知识库盘点、版本冲突对账、证据回链与诚实拒答协议 |
| `README.md` | 无依赖 | 资源清单、自动发现 CLI 调用、输入输出契约与异常恢复表 |
| `references/kb-qa-playbook.md` | 无依赖 | 多格式读取、CJK+EN 分块检索、版本差异与别名等价规则、非死锁校验说明 |
| `references/uncertainty-taxonomy.json` | 无依赖 | 机器可读回答状态码、文件读取状态码与不确定性分类表（v2.0.0） |
| `references/config-schema.json` | 无依赖 | 知识库索引与检索器配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 文件清单、别名映射、版本差异、边界诊断与问答回链 Schema |
| `scripts/index_and_query_kb.py` | Python 3.9+ stdlib（自动探测 `pdftotext` / `fitz`） | 自动发现 `/input` 与 `case.json`/`questions*`，解析 `.docx`/`.pdf`/`.csv`/`.tsv`/`.json`/`.md`/`.txt`/`.yaml`，计算 SHA-256、别名等价映射、版本数值/论断差异，并运行 CJK+EN BM25 检索与缺证诊断 |
| `scripts/validate_kb_qa_output.py` | Python 3.9+ stdlib | 非死锁确定性校验：仅对交付物缺失/损坏、空 `result`/动态 `output_contract` 缺失、`case_id` 不匹配、未替换占位符返回 `exit 1` (`critical_errors`)；其余引用/完备性/回溯问题输出为 `warnings[]` (`exit 0`) |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端中英双语使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_kb_qa_skill.py` | Python 3.9+ stdlib | 单元测试（CJK+EN BM25、`.docx`+`.md` 解析、版本差异、别名映射、无 `case.json` 容错、关键错误 `exit 1`、建议警告 `exit 0`）+ Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤（支持路径自动发现）

```bash
# 1. 盘点知识库目录、哈希、别名与版本差异，并执行 CJK+EN BM25 检索（< 2s）
#    所有参数均支持自动发现（--input-dir 默认探测 /input, /app/input, ./input, cwd）
python3 -B /skills/weekly-skill/scripts/index_and_query_kb.py \
  --input-dir /input \
  --out /app/work/kb_index.json \
  --md-out /app/work/kb_report.md

# 2. 核对 kb_index.json 与原文后，生成 /app/output/result.json（及 output_contract 指定文件）

# 3. 运行非死锁确定性校验（仅 critical_errors 非空时返回 exit 1）
python3 -B /skills/weekly-skill/scripts/validate_kb_qa_output.py \
  --case-json /input/case.json \
  --index-json /app/work/kb_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 重复副本与别名文件 | `duplicate_groups[]` 与 `alias_equivalence_map[]` | 保留全部路径别名并标注 `canonical_path`，引用时绑定规范路径与 `sha256_prefix` |
| 同文献多版本数值或论断冲突 | `version_families[].has_conflict: true`（`numeric_diffs` / `claim_diffs`） | 并列引出 `v1`/`v2` 版本标签、哈希与定位，标为 `conflicting_sources` 与 `version_conflict` |
| 文件无权限 / 加密 / 纯扫描件 | `boundary_diagnostics` 中 `unreadable_or_restricted` / `encrypted` / `needs_ocr` | 严禁猜测内容，相关问题标为 `unreadable_or_restricted` 并列出受阻文件名 |
| 知识库无支撑证据 | `likely_unanswerable_in_kb: true` 且原文核对无依据 | 标为 `insufficient_evidence_in_kb` 并写明 `missing_evidence_note`，严禁凭常识或外部 Zotero 脑补 |
| 缺失 `case.json` 或变体文件名 | `case_json_found: false` 或存在 `questions*.json`/`queries*` | 自动从 `case.json`/`task.md`/`questions*` 发现问题，无 traceback 降级运行 |
