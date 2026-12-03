# Academic AI-Feature Context Judgment (`ai-53cb5f80`)

本 Skill 面向「科研写作｜语境判别：AI 特征是否构成编辑问题」（`ai-53cb5f80`），指导 Agent 在不改写原文、不扩大候选范围的前提下，对 Word（`.docx`）原稿中由脚本/高亮/批注标出的候选表达逐项作出严格二元判别（`应修改` / `应保留`），并输出可回查原文依据与边界保护说明。

---

## 1. 包结构与 M01/M02 对应说明

| 路径 | 角色（M01/M02） | 说明 |
| --- | --- | --- |
| `SKILL.md` | M01（Skill 本体） | 6 步执行流程、四闸门判别、边界红线与状态机规范 |
| `README.md` | M01（使用说明） | 加载方式、依赖、配置、异常处理与复现指南 |
| `scripts/extract_docx_candidates.py` | M01（确定性提取脚本 v2.0.0） | 纯 Python 3 标准库解析 `.docx` 正文、表格、候选映射表、黄色高亮（含跨 run 合并）与原生批注，提取 `global_boundary_anchors` 跨节边界卡，支持 `candidate_groups` 合并与 SHA-256 校验 |
| `scripts/validate_judgment_output.py` | M01（确定性校验脚本 v2.0） | 8 项硬校验：必填字段、动态 `output_contract`、ID 1-to-1 覆盖、严格二元标签、原文引文核验、防改写红线、边界保护检查、语境锚点具体性与防雷同复制校验 |
| `references/decision-framework.md` | M01（规则与领域手册） | 表层触发 vs 语境问题辨析、6 类受保护学术功能、严重误伤红线、多学科示例 |
| `references/output-schema.json` | M01（输出契约 Schema） | `/app/output/result.json` JSON Schema |
| `references/config-schema.json` | M01（可复用配置 Schema） | 体裁、语言、作者编辑范围、锁定范围、上下文窗口等配置定义 |
| `examples/m02_synthetic_run_record.json` | M02（公开开发运行记录） | 基于合成 CS 开题报告夹具端到端运行提取与校验脚本的完整 JSON 记录 |
| `examples/m02_walkthrough.md` | M02（复现说明） | 复现命令、配置、步骤与异常状态核验记录 |

> **关于 M02 数据来源的如实说明**：通过 `playground task download --challenge-id ai-53cb5f80` 拉取的 Wenyon 公开数据包（`paper2arm-task-ai-53cb5f80-6f25db7e@1`）仅包含 `common/task-instruction.txt`、`common/output-requirements.md` 与 `cases/C01..C03/input.json`，未附带 `P01_公开开发案例.docx` 原稿文件。因此本包中的 M02 记录采用明确标记为 `synthetic_example: true` 的最小合成计算机开题报告示例完成真实脚本全链路执行与校验，绝不伪造官方案例内容。

---

## 2. 运行依赖与环境要求

- **Python 版本**：Python 3.9+（**仅使用标准库**：`argparse`、`hashlib`、`json`、`pathlib`、`re`、`sys`、`xml.etree.ElementTree`、`zipfile`；无需安装 `python-docx`、`lxml` 或任何第三方 pip 包，亦无需联网）。
- **Harbor 标准挂载路径**：
  - Skill 挂载：`/skills/weekly-skill`
  - 输入路径：`/input/case.json`（及相对路径引用的 `.docx`、`common/task-instruction.txt`、`common/output-requirements.md`）
  - 工作目录：`/app/work`
  - 输出路径：`/app/output/result.json`

---

## 3. 调用与复现步骤

### 3.1 抽取候选与上下文
```bash
python3 /skills/weekly-skill/scripts/extract_docx_candidates.py \
  --input-json /input/case.json \
  --context-window 2 \
  --out /app/work/extracted_candidates.json
```
可选参数：
- `--docx PATH`：显式指定 `.docx` 路径（未指定时自动按 `input.json` 中 `material.path` 解析并在输入目录兜底查找）。
- `--config PATH`：传入自定义 JSON 配置文件（参见 `references/config-schema.json`）。

### 3.2 生成判别结果并校验
按 `SKILL.md` 第 3–5 步完成语境判别并写出 `/app/output/result.json` 后，运行：
```bash
python3 /skills/weekly-skill/scripts/validate_judgment_output.py \
  --output /app/output/result.json \
  --extracted /app/work/extracted_candidates.json \
  --input-json /input/case.json
```
- 退出码 `0`：7 项校验全部通过。
- 退出码 `1`：存在漏项、重复、越界候选、非二元结论、原文引文失配、夹带改写稿或缺失边界保护说明，需按返回的 `errors` 列表修正后复验。

---

## 4. 可配置参数（S3 复用性）

支持通过 `--config` 或输入上下文覆盖以下参数（详见 `references/config-schema.json`）：
- `genre`：文稿体裁（如 `medical_review` / `ecology_paper` / `sociology_proposal` / `cs_proposal` / `general_academic`）
- `language`：`zh` / `en` / `bilingual`
- `author_scope`：作者指定的审查范围说明
- `locked_ranges`：明确只读或受保护的段落/章节标识列表
- `context_window`：默认前后提取 `2` 个非空段落，复杂跨段论证可增大至 `4` 或结合 `document_outline` 检索全文
- `strict_binary`：强制 `应修改` / `应保留` 二选一（默认 `true`）
- `require_quote_verification`：要求 `traceable_evidence.quote` 必须与 `.docx` 原文子串匹配（默认 `true`）

---

## 5. 状态机与失败处理（S4 复现与记录）

- **`成功`**：`.docx` 完整可读、候选全部 1-to-1 覆盖且 `validate_judgment_output.py` 返回 `0`。
- **`部分完成`**：部分候选因原文缺页/批注断裂无法安全定论，仅输出可核对项并在 `uncertainties` 标明缺项。
- **`无法判断`**：`.docx` 内未检测到任何高亮、批注或可映射候选，禁止凭空构造候选，诚实汇报脚本扫描计数。
- **`失败`**：`.docx` 缺失、非合法 ZIP/OpenXML 包或关键输入损坏；如实记录错误原因。

---

## 6. 提交前自查清单
1. `result.json` 顶层包含 `case_id`、`result`、`evidence`、`status`、`uncertainties`，且保留 `output_contract` 所有要求字段。
2. 候选编号与输入 `.docx` / `candidate_groups` 100% 一一对应，同组序数候选（如 `C01-8`、`C03-12`）未拆分成多条。
3. 没有任何字段输出改写后文本或替换稿。
4. 每条 `应保留` 均说明了不可损伤的学术功能；每条 `应修改` 均同时写明「只清理对象」与「不可丢失信息」。
5. `evidence` 已记录输入 `.docx` SHA-256、脚本版本与可复现设置（模型版本、温度/随机设置说明）。
