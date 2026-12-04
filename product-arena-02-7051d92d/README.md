# Academic Language Polishing (`product-arena-02-7051d92d`, Writing 02)

本 Skill 面向 **写作02｜学术语言润色（`product-arena-02-7051d92d`）**，提供零第三方依赖（Python 3.9+ 标准库）的分句级不变量审计、限定词强度守恒检测、全篇术语/缩写一致性回扫与 10 项保真校验工具链，确保 **改得对、说得像、没改坏、讲得清**。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无 | YAML frontmatter 与 5 步最小编辑保真润色规范 |
| `README.md` | 无 | 资源说明、CLI 命令与自查清单 |
| `GITHUB_URL.txt` | 无 | 公开 GitHub 仓库目录链接 |
| `references/academic-polishing-playbook.md` | 无 | 限定词强度守恒表、否定/量化词保护、术语一致性、中式英语与去 AI 味对照规则 |
| `references/config-schema.json` | 无 | 运行配置 Schema |
| `references/output-schema.json` | 无 | `deliverable`、`glossary`、`change_log`、`preserved_facts` 与 `output-contract` Schema |
| `scripts/audit_manuscript_polish.py` | Python 3.9+ stdlib | 分句抽取受保护不变量（数值/单位/引文/LaTeX/否定词/限定强度等级）、术语变体漂移与宣传/AI 腔扫描 |
| `scripts/build_polish_output.py` | Python 3.9+ stdlib | 生成 `/app/output/result.json` 与 `/app/output/polished_manuscript.md` |
| `scripts/validate_polish_output.py` | Python 3.9+ stdlib | 10 项确定性校验（数值/引文/LaTeX/锁定段保真、限定强度防升级、否定范围留存、术语统一回扫、逐句修改留痕） |
| `examples/synthetic_walkthrough.md` | 无 | 100% 合成端到端示例 |
| `examples/synthetic_result_sample.json` | 无 | 合成示例输出 `result.json`（`synthetic_example: true`） |
| `tests/test_writing02.py` | Python 3.9+ stdlib | 合规性、正向端到端及 9 项负面拦截单测 |

---

## 2. 运行命令

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript_polish.py \
  --input-dir /input --out /app/work/polish_audit.json --md-out /app/work/polish_audit.md

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/build_polish_output.py \
  --case-json /input/case.json --audit /app/work/polish_audit.json \
  --polished /app/work/polished_manuscript.md --meta /app/work/polish_meta.json --out-dir /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_polish_output.py \
  --case-json /input/case.json --audit /app/work/polish_audit.json \
  --out-dir /app/output --report /app/work/validation_report.json
```
