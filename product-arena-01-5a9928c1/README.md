# Scientific Literature Translation & Verification (`product-arena-01-5a9928c1`, Reading 03)

本 Skill 面向 **阅读03｜文献翻译（`product-arena-01-5a9928c1`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的科研文献双语对照翻译工作流与确定性质量核验器，聚焦 **术语稳、段落全、关系准、可核验** 四大核心标准。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步术语锁定、分段对照翻译与保真自检协议 |
| `README.md` | 无依赖 | 交付清单、CLI 调用步骤与异常恢复表 |
| `references/translation-playbook.md` | 无依赖 | 术语表强约束、跨页/跨栏分段策略、否定与数值保护及 10 点自检口径 |
| `references/config-schema.json` | 无依赖 | 翻译方向、术语强锁与引用/公式保护配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 与双语对齐输出契约 Schema |
| `scripts/prepare_translation_workorder.py` | Python 3.9+ stdlib（自动探测 `pdftotext`） | 多栏 PDF/DOCX/TXT 语义分段、受保护 token（数字/单位/引文/图表号/公式/否定词）抽取与术语表构建 |
| `scripts/validate_translation_output.py` | Python 3.9+ stdlib | 10 项确定性译文核验：1:1 段号对齐、原文逐字保真、术语一致性强制回查、数字与引文防漏、否定极性保护 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端调用指南 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 生成分段工作单、受保护 token 与待锁定术语表
python3 -B /skills/weekly-skill/scripts/prepare_translation_workorder.py \
  --input-dir /input \
  --out /app/work/translation_workorder.json \
  --md-out /app/work/translation_workorder.md

# 2. 按工作单逐段翻译并交付 /app/output/result.json

# 3. 运行 10 项确定性译文与术语一致率校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_translation_output.py \
  --case-json /input/case.json \
  --workorder-json /app/work/translation_workorder.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 原文含跨栏 / 跨页断裂段落 | `pdftotext -bbox-layout` 双栏重排与尾词连字检测 | 按左栏→右栏正确阅读顺序切段并标出跨页位置，防止译文错位拼接 |
| 扫描件或无文字层 PDF | 页面字符数 `< 40` (`unreadable_pages`) | 标记受影响段为 `segment_status: "unreadable"` 并写入 `uncertainties`，绝不盲猜译文 |
| 术语译名飘移或一词多译 | `validate_translation_output.py` 检测到词表锁定违规 | 报错定位到具体 `segment_id` 与冲突术语，强制统一回填后再验收 |
| 否定词或限定条件丢失 | 原文含 `not`/`non-significant`/`only if` 而译文缺否定/限定标记 | 阻断验收（exit 1），提示译者逐句核对否定极性与限定范围 |
| 数字 / 单位 / 引文 / 图表号漏译 | `validate_translation_output.py` 比对受保护数值与 `[N]`/`Fig. N` 编号 | 精准报告缺失数值或编号所在 `segment_id`，人工或自动补回后重跑 |
| 公式或图片表格无法识别 | 原文存在 `(cid:...)` 或图片型表注释 | 原样保留占位并列入人工复核清单 `uncertainties` |
