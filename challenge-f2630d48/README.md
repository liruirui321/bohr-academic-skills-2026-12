# Scientific Figure Text Correction & Bilingual Typography (`challenge-f2630d48`, G04)

本 Skill 面向 **科研绘图｜G04｜文字修正与中英双语排版（`challenge-f2630d48`）**，针对 `original.png`（含 `font_rules.json`、`terms.json`、`capability_scope.json`）及 SVG 原稿，实现错字/符号/公式定点精准替换、词表驱动的中英双语转换、长标题自动折行与字号适配、零重叠碰撞检测及 `figure.png` + `labels_check.json` + `result.json` 交付。

---

## 1. M01 资源清单（v1.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步文字修正与双语排版工作流、语言锁死与防截断红线 |
| `README.md` | 无依赖 | 交付说明、CLI 用法与异常处理 |
| `references/bilingual-typography-playbook.md` | 无依赖 | G04 四维评分细则、典型场景路由与 10 点自检清单 |
| `references/output-schema.json` | 无依赖 | `figure.png`、`labels_check.json`、`result.json` 契约 Schema |
| `references/config-schema.json` | 无依赖 | 语种锁死与非目标图形保护配置 |
| `scripts/inspect_text_figure_case.py` | Python 3 + Pillow | 盘点 `case.json`、`original.png` 尺寸、`font_rules.json`、`terms.json` 与 `output_contract` |
| `scripts/apply_text_and_bilingual_layout.py` | Python 3 + Pillow | 对指定 `bbox` 局部采色擦除、CJK/Latin 自动折行排版、生成 `figure.png`、`labels_check.json` 与 `result.json` |
| `scripts/audit_text_figure_output.py` | Python 3 + Pillow | 10 项确定性审计：错字清除验证、科学符号/限定保留、语种一致、无重叠越界、契约字段与 PNG 完整性校验 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 命令行复现指南 |
| `examples/synthetic_result_sample.json` | 无依赖 | 示例 `result.json` |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 链接 |
