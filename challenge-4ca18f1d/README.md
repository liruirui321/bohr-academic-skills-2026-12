# Academic Bilingual Terminology Library Curator (`challenge-4ca18f1d`, Writing 25)

本 Skill 面向 **科研写作｜专业领域中英术语库建设（`challenge-4ca18f1d`）**，提供一套离线优先、可全链路追溯原文引文的**通用科研中英术语库建设、审计与维护工作流**（含声明领域验证样例集 `examples/declared_library/`）。

---

## 1. M01 资源清单与版本说明（v1.0.0）

| 路径 | 版本 | 来源与依赖 | 职责说明 |
| --- | :-: | --- | --- |
| `SKILL.md` | `1.0.0` | 原创核心规范（无外网/无外部包） | 7 步中英术语抽取、双语校准、同源去重、待补证隔离与 7 件套校验协议 |
| `README.md` | `1.0.0` | 原创交付文档 | M01 清单、CLI 用法、离线/异常恢复表与验证指标说明 |
| `references/terminology-playbook.md` | `1.0.0` | 原创双语编审手册 | `audit`/`build`/`maintain` 三模式细则、同论文多入口合并、4 类 `pending` 错误码与审核状态分离规则 |
| `references/output-schema.json` | `1.0.0` | 对齐 `common/output-requirements.md` | 7 份交付文件（`terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`）完整字段契约 |
| `references/config-schema.json` | `1.0.0` | 原创配置契约 | `mode`、`offline_only`、`dedup_same_paper`、`require_verbatim_quote` 与严禁凑数开关 |
| `scripts/inspect_term_case.py` | `1.0.0` | Python 3.9+ 标准库（零第三方依赖） | 确定性解析 `input.json`、旧表、旧证据、变更请求、来源卡与同论文重复入口，生成任务检查单 |
| `scripts/validate_term_bundle.py` | `1.0.0` | Python 3.9+ 标准库（零第三方依赖） | 12 项确定性完整性校验：防断链、防伪造引文、防无学术来源条目、防同源复计、防静默删词、防伪造在线检索 |
| `examples/declared_library/` | `1.0.0` | 合成公开演示库（电化学与催化表征子方向） | 含 `input.json`、`source-cards/` 及通过 12 项校验器 exit 0 的完整 7 件套交付样例 |
| `examples/walkthrough.md` | `1.0.0` | 原创复现说明 | CLI 调用与自检指令 |
| `GITHUB_URL.txt` | `1.0.0` | 竞赛要求 | 公开 GitHub 目录链接 |

---

## 2. 运行方式与无依赖保证

- **零第三方依赖**：脚本严格使用 Python 3.9+ 标准库，不联网、不依赖外部库或个人凭据。
- **案例输入预检**：
  ```bash
  python3 /skills/weekly-skill/scripts/inspect_term_case.py \
    --input-json /input/cases/C03/input.json \
    --out /app/work/case_inspection.json
  ```
- **7 件套输出校验（12 项检查）**：
  ```bash
  python3 /skills/weekly-skill/scripts/validate_term_bundle.py \
    --out-dir /input/outputs/C03 \
    --input-json /input/cases/C03/input.json
  ```

---

## 3. 异常、离线与边界恢复表

| 场景 | 应对策略 |
| --- | --- |
| 原文献只有摘要或仅有来源卡 | `read_scope` 如实记 `abstract_only` / `excerpt_only`，缺乏明确定义或边界的条目移入 `pending.json`（`unread` / `missing`） |
| 两份材料实为同一论文的不同入口 | 以规范化标题或 DOI 识别为同一 `work_id`，只计 1 份原始文献并在 `changes.json` 记合并 |
| 旧表条目仅引用未核验笔记、无学术引文 | 从 `terms.json` 降入 `pending.json`（`missing`），保留原 `term_id` 并记录 `before`/`after` |
| 离线状态下外部全文链接无法访问 | 如实记录 `access_failed` 及影响范围，`run-log.json` 标注 `network_used: false`，严禁编造引文 |
| 条目数量不足目标数量（如 6 条只核实 5 条） | 允许不足并在 `summary.md` 说明原因，严禁为凑数降低证据门槛或编造定义 |
