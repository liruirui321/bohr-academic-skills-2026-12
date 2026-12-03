# Academic Bilingual Terminology Playbook (`challenge-4ca18f1d`, Writing 25)

> 本手册服务于 **科研写作｜专业领域中英术语库建设（`challenge-4ca18f1d`）**，覆盖 `audit`（核对旧表）、`build`（文献建新表）、`maintain`（依据变更请求维护旧表）三种模式与可核查证据约束。

---

## 一、三模式执行协议

| 模式 | 典型输入 | 核心动作与强制留痕 |
| --- | --- | --- |
| `audit` (C01) | `existing-library.json`、`existing-evidence.json`、`sources.json`、`source-cards/` | 逐条核对旧表术语是否具备学术原文短引文；将重复词形归并、概念冲突或无学术来源的旧笔记降入 `pending.json`；保留原 `term_id` 并在 `changes.json` 写明 `before`/`after`/原因 |
| `build` (C02) | `brief.json`、`sources.json`、`source-cards/` | 从给定离线材料抽取规范中英术语、定义与使用边界；仅收录有原文可回查依据的条目（`status=collected`），证据不足概念放 `pending.json`，禁止凑数；`run-log.json` 诚实写 `network_used=false` |
| `maintain` (C03) | 旧表、旧证据、`change-requests.json`、`sources.json`、`source-cards/` | 递增 `library_version`，逐条处理公开变更请求：核对边界、归并重复词形（在 `changes.json` 写 `merged_into`）、合并同篇论文多入口为同一 `work_id`、如实记录全文未取得的影响与 `pending` 项；严禁静默删除旧 `term_id` |

---

## 二、同源去重与引文真值规则

1. **来源卡与索引防重复计数**：同一篇文献在 `sources.json` 与 `source-cards/` 中成对出现，代表同一来源的结构化版与阅读版，**只计 1 份文献，分配同一 `work_id`**。
2. **同篇论文多入口去重**：若两份来源拥有相同 DOI、相同规范化标题或被标记为同论文不同数据库入口，必须在 `sources.json` 中合并/关联为同一 `work_id`，在 `evidence.json` 避免当作两条独立文献重复佐证同一主张。
3. **禁止编者转述冒充引文（Verbatim Quote Only）**：
   - `evidence.json` 中的 `quote` 必须直接取自 `sources.json` 或 `source-cards/` 的 `excerpts[].quote`；
   - `support_type` 严格三选一：`term_usage` / `definition` / `bilingual_mapping`；
   - 仅出现关键词（keyword occurrence）不等于完成定义核验（`definition`）。
4. **阅读范围诚实声明**：只读到摘要、片断摘录或标题关键词时，`read_scope` 必须如实标注为 `abstract_only` / `excerpt_only` / `card_only`，不得冒充 `full_text`。

---

## 三、待补证状态（4 类规范错误码）与审核状态隔离

| 原因码 (`pending_code`) | 适用条件 | `status_reason` 写法要求 |
| --- | --- | --- |
| `missing` | 原始输入或材料未提供该条目所需依据/字段 | 写明缺少定义原文、缺少中英对照依据或缺少文献线索 |
| `unread` | 本地已有材料或入口，但本轮尚未读取相应全文章节 | 写明未读范围（如 `abstract_only`，需全文第几节确认边界） |
| `access_failed` | 全文链接/外部检索离线受限或访问失败（不可联网） | 明确标注离线受限或访问失败及对当前结论的影响 |
| `concept_mismatch` | 中英文表达在概念内涵或适用范围上确实不对应 | 指出中英差异点（如广义/狭义混淆或不同表征方法混用） |

> **关键状态分离**：`status: "collected"` 仅表示“整理者已初步收录并附带有限文献引文”，**绝不等同于同行或专家评审通过**。必须在每条术语独立保留 `"review_status": "unreviewed"`（或 `"pending_expert_review"`），不得写成 `"approved"` 或 `"verified_by_expert"`。

---

## 四、7 份交付文件最小契约与无依赖校验

- `terms.json`（含 `library_version`、`terms`）
- `pending.json`（含 `terms`，即使为空也输出 `{"terms": []}`）
- `sources.json`（含 `sources`，每条含 `source_id`、`work_id`、`language`、`read_scope`、`excerpts`）
- `evidence.json`（含 `evidence`，通过 `source_id` + `excerpt_id` 回查原文）
- `changes.json`（含 `changes`，记录每条旧 `term_id` 的去向、合并目标与 `before`/`after`；`actor="agent"` 或 `"human"`）
- `run-log.json`（含模型、工具、模式、`network_used`、起止时间、已知限制）
- `summary.md`（完成数量、待补证说明、关键修订与未完成边界）
- `raw/`（推荐：保存未经人工改动的自动原始输出快照）
