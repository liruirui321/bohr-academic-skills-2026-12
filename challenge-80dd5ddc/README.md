# Research Knowledge-Base QA & Provenance Verifier (`challenge-80dd5ddc`)

本 Skill 面向 **科研资料管理｜科研知识库问答（`challenge-80dd5ddc`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的跨目录多格式知识库盘点、SHA-256 去重与版本谱系识别、BM25-like 本地证据检索、逐句带版本回链问答与缺证诚实拒答校验流程，确保回答中的每个论断都能回到具体文件、具体版本和原文片段，没有依据时敢于明确说明缺什么。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步科研知识库盘点、版本隔离与证据回链问答协议 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/kb-qa-playbook.md` | 无依赖 | 多格式读取、重复文件/版本差异识别、回链粒度与缺证拒答规则 |
| `references/uncertainty-taxonomy.json` | 无依赖 | 机器可读回答状态码、文件读取状态码与不确定性分类表 |
| `references/config-schema.json` | 无依赖 | 知识库索引与检索器配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 文件清单、版本谱系与问答回链 Schema |
| `scripts/index_and_query_kb.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 遍历 `/input` 计算哈希、识别权限/加密/扫描件、聚类重复与版本并检索问题相关原文片段 |
| `scripts/validate_kb_qa_output.py` | Python 3.9+ stdlib | 10 项确定性输出校验：文件盘点守恒、引用版本与哈希匹配、逐字回溯、缺证拒答与防外部编造检查 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端使用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_kb_qa_skill.py` | Python 3.9+ stdlib | 单元测试 + 9 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点知识库目录、哈希、版本关系，并对输入问题执行本地片段召回
python3 -B /skills/weekly-skill/scripts/index_and_query_kb.py \
  --input-dir /input \
  --out /app/work/kb_index.json \
  --md-out /app/work/kb_report.md

# 2. 基于召回片段与原文核对完成 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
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
| 重复副本与别名文件 | `sha256_prefix` 相同或规范化文件名相近 | 归入 `duplicate_groups[]` 保留全部路径别名，引用时指向主规范文件与哈希 |
| 同一文献多版本并存且数值冲突 | `version_families[]` 含 `v1`/`v2`/`draft`/`final` 且文本不一致 | 并列展示不同版本片段与版本标签，标为 `conflicting_sources` 与 `version_conflict` |
| 文件无权限 / 加密 / 纯扫描件 | `read_status` 为 `unreadable_permission`/`encrypted`/`needs_ocr` | 不猜测内容，相关问题标为 `unreadable_or_restricted` 并列明缺失文件名 |
| 知识库中无任何支撑证据 | 检索得分全低且原文核对无对应事实 | 强制标为 `insufficient_evidence_in_kb` 并写明 `missing_evidence_note`，严禁凭常识编造 |
| 提及外部私人库（如 Zotero/未提供出版商修订版） | 出现未授权外部来源宣称 | 明确界定仅核对当前本地授权文件集，不编造外部未见版本 |
