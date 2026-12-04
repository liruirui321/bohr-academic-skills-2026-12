# Methods & Experiments Section Writer (`product-arena-05-64faa4a2`)

本 Skill 面向 **写作09｜方法与实验章节写作（`product-arena-05-64faa4a2`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的实验事实抽取、跨文件参数冲突检测、六要素结构化拆解与可溯源成稿校验流程，围绕 **写得全、写得准、做得着、说得住** 四个核心目标设计。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步方法与实验章节写作协议、零编造红线与输出约定 |
| `README.md` | 无依赖 | 资源清单、快速调用命令、异常处置表 |
| `references/methods-playbook.md` | 无依赖 | 六要素规范、冲突处置规则、可复现性清单与状态判定细则 |
| `references/element-taxonomy.json` | 无依赖 | 机器可读六要素字段定义与缺口分类表 |
| `references/config-schema.json` | 无依赖 | 配置参数 Schema（参数溯源、训练/验证/测试隔离、冲突策略） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化输出契约 Schema |
| `scripts/extract_experiment_facts.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 扫描 `/input` 配置、代码、日志与草稿，抽取参数/版本/硬件/划分并检测跨源冲突与缺失项 |
| `scripts/validate_methods_output.py` | Python 3.9+ stdlib | 10 项确定性校验：契约对齐、六要素齐全、训练/验证/测试分离、冲突不遗漏、局限性具体化、逐字溯源 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端使用示例（非正式案例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明） |
| `tests/test_methods_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点 /input 实验配置、代码、日志与草稿，检测跨文件冲突和缺失项
python3 -B /skills/weekly-skill/scripts/extract_experiment_facts.py \
  --input-dir /input \
  --out /app/work/extracted_facts.json \
  --md-out /app/work/extracted_facts.md

# 2. 按六要素生成可编辑章节成稿与 /app/output/result.json（冲突与缺口显式留给作者确认）

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_methods_output.py \
  --case-json /input/case.json \
  --extracted-json /app/work/extracted_facts.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 配置文件、日志与草稿参数冲突 | `conflicts[]` 非空（如 `lr=1e-4` vs `1e-3`） | 标记 `verification_status: "conflict_detected"`，写入 `conflicts_and_gaps` 与 `author_confirmation_items`，禁止静默自选或报告 `status: "success"` |
| 缺少随机种子、重复次数或软硬件版本 | `missing_reproducibility_signals[]` 非空 | 显式写入 `author_confirmation_items` 与 `uncertainties`，严禁补写默认种子（如擅自写 `seed=42`） |
| 局限性为空洞套话 | 命中 `GENERIC_LIMIT_RE`（如 "future work will improve performance"） | 校验脚本直接报错退回，要求结合数据/模型边界写出具体失效场景 |
| PDF 材料无法解析文本 | `unreadable_files[]` 含 `pdftotext` 失败记录 | 写入 `uncertainties` 并将 `status` 标为 `partial` 或 `cannot_determine` |
