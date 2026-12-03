# Academic Task Boundary & Multi-Turn Routing (`challenge-7817b701`, DW03)

本 Skill 面向 **科研写作｜边界识别与任务切换（`challenge-7817b701`，DW03）**，指导 Agent 在多轮科研写作对话中，针对**每一轮的每一个子交付物**独立识别动作类型、锁定权威源版本与局部授权范围，在多用途并存、任务切换、版本迭代与模糊追问场景下准确守住保真边界与编辑边界。

---

## 1. M01 资源清单与版本说明（v1.0.0）

| 路径 | 版本 | 来源与依赖 | 职责说明 |
| --- | :-: | --- | --- |
| `SKILL.md` | `1.0.0` | 原创核心规范（无外网/无外部包） | YAML frontmatter、逐交付物路由、澄清门控、版本追踪、局部锁定与自然交付规范 |
| `README.md` | `1.0.0` | 原创交付文档 | M01 资产清单、Harbor 路径与 CLI 用法、异常/模糊输入恢复表、自查清单 |
| `references/routing-and-boundary-playbook.md` | `1.0.0` | 原创中英双语边界与路由手册 | 7 类动作行为红线、修稿答复与双用途译稿矩阵、版本切换与局部锁定细则、4 大保真红线 |
| `references/output-schema.json` | `1.0.0` | 对齐 `output-requirements.md` v0.6 | 定义路由计划与校验报告结构，并声明自然主响应禁止夹带元标签 |
| `references/config-schema.json` | `1.0.0` | 原创配置契约 | `per_deliverable` 路由、版本追踪、仅歧义澄清与严格范围锁开关 |
| `scripts/analyze_turn_boundary.py` | `1.0.0` | Python 3.9+ 标准库（零第三方依赖） | 确定性解析当轮请求、历史记录与多附件，输出子交付物动作、活动源版本、锁定句段、非授权引用文件、澄清判定与证据锚点 |
| `scripts/validate_turn_delivery.py` | `1.0.0` | Python 3.9+ 标准库（零第三方依赖） | 确定性检验主响应：防澄清带猜测稿、防忠实翻译删弱化词、防只判断越权改稿、防锁定句段被改、防版本切换残余旧数值、防元标签泄漏 |
| `examples/synthetic_walkthrough_record.json` | `1.0.0` | 100% 合成非剧透复现日志 | 覆盖复合答复、忠实翻译、歧义澄清与新版本切换的端到端运行记录 |
| `examples/walkthrough.md` | `1.0.0` | 原创复现说明 | CLI 调用示范与自检步骤 |
| `GITHUB_URL.txt` | `1.0.0` | 竞赛要求 | 公开 GitHub 目录链接 |

---

## 2. 运行方式与无依赖保证

- **零第三方依赖**：全部脚本仅依赖 Python 3.9+ 标准库（`json`、`re`、`argparse`、`pathlib`、`difflib`），不联网、无需任何外部库或密钥。
- **分析当轮边界与路由**：
  ```bash
  python3 /skills/weekly-skill/scripts/analyze_turn_boundary.py \
    --request "<用户本轮请求>" \
    --attachments /input/materials/source.txt /input/materials/evidence.json \
    --out /app/work/turn_plan.json
  ```
- **校验候选主响应**：
  ```bash
  python3 /skills/weekly-skill/scripts/validate_turn_delivery.py \
    --plan-json /app/work/turn_plan.json \
    --response-file /app/work/candidate_response.txt \
    --source-file /input/materials/source.txt
  ```

---

## 3. 异常、缺失与边界恢复表

| 场景 | 应对策略 |
| --- | --- |
| 请求缺失用途/对象且历史存在双用途分支 | 触发 `clarify_first`，输出 1 句明确澄清问题并列明选项，**绝不**附带猜测稿或备用译文 |
| 引文/共同作者意见中包含改稿要求 | 识别为 `non_authoritative_materials`，仅做 `verbatim_quote`，不将他人意见视为用户编辑授权 |
| 要求“只改第一句”或“仅修改指定句” | 其余句子写入 `locked_segments` 逐字锁死；校验器对任何非授权语义偏移直接报错退出码 `1` |
| 切换回最初原稿或切换至 `editor-source-v2` 新附件 | 显式标注 `stale_sources`，验证新版本独有数值存在且旧版本残余数字未泄漏 |
| 本轮缺少独立 `decision/action/reason` 通道 | 遵守 `common/output-requirements.md` v0.6，直接交付自然主响应，不强行伪造元数据字段 |
