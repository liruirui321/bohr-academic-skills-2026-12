# Academic Language Polishing / 学术语言润色 (`product-arena-02-7051d92d`, V2.2)

本 Skill 面向 **写作02｜学术语言润色（`product-arena-02-7051d92d`）**，提供零第三方依赖（Python 3.9+ 标准库）的分句级不变量审计、数值/引文/限定强度守恒 Diff、全篇术语一致性回扫与非死锁诊断校验工具链，确保 **改得对、说得像、没改坏、讲得清**。

---

## 1. 交付文件清单（V2.2.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | 双语（CN+EN）YAML frontmatter 与 4 步核心工作流 |
| `README.md` | 无 | 使用说明、脚本接口、适用范围与校验规范 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/academic-polishing-playbook.md` | 无 | 限定词强度守恒表、否定/量化词保护、术语一致性、中式英语与去 AI 味对照规则 |
| `references/config-schema.json` | 无 | 运行配置 Schema |
| `references/output-schema.json` | 无 | `deliverable`、`glossary`、`change_log`、`preserved_facts` 与 `output_contract` Schema |
| `scripts/audit_manuscript_polish.py` | Python 3.9+ stdlib | 空目录安全的自动路径发现；抽取分句级不变量、术语变体与冲突；支持 `--emit-result` 组装对称 `result.json` |
| `scripts/validate_polish_output.py` | Python 3.9+ stdlib | 非死锁诊断校验：检查顶层键对称性、禁止复制 path 键与多余 sidecar、阻断关键错误（`exit 1`）并输出结构化 `warnings` |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成端到端示例说明 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（`synthetic_example: true`） |
| `tests/test_writing02.py` | Python 3.9+ stdlib | Harbor 合规性、空目录/`.DS_Store`回退、`--emit-result`、契约纯度与关键/建议校验单测 |

---

## 2. 快速运行命令（支持自动路径发现）

```bash
# Step 1: 审计原文不变量与术语漂移（< 1s）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript_polish.py \
  --out /app/work/polish_audit.json --md-out /app/work/polish_audit.md

# Step 2: 撰写 /app/work/polished_manuscript.md 与 polish_meta.json 后组装对称交付物
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript_polish.py \
  --out /app/work/polish_audit.json --emit-result --out-dir /app/output

# Step 3: 非死锁诊断校验（critical_errors 为空即 exit 0）
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_polish_output.py \
  --out-dir /app/output --report /app/work/validation_report.json
```

---

## 3. 适用范围与限制
- **适用**：英文、中文或双语论文草稿、摘要、基金申请书与审稿回复的最小编辑保真润色。
- **限制**：纯内容问答而不涉及改稿时不应擅自改写原文；扫描版无文本层 PDF 需先 OCR 后再审计。
