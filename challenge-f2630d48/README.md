# Scientific Figure Text Correction & Bilingual Typography (`challenge-f2630d48`, G04)

本 Skill 面向 **科研绘图｜G04｜文字修正与中英双语排版（`challenge-f2630d48`）**，支持空/隐藏目录安全回退与自动输入发现、错字/符号/公式定点精准替换、词表驱动的中英/双语转换、科学单位原子化折行与字号适配、非目标区域像素锁死、零重叠碰撞检测及 `figure.png` + `labels_check.json` + 对称 `result.json` 交付（零多余副产物）。

---

## 1. 资源清单（v2.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步文字修正与双语排版工作流、语言锁死与防截断红线 |
| `README.md` | 无依赖 | 交付说明、CLI 用法与异常处理 |
| `references/bilingual-typography-playbook.md` | 无依赖 | G04 四维评分细则、典型场景路由与 10 点自检清单 |
| `references/output-schema.json` | 无依赖 | `figure.png`、`labels_check.json`、`result.json` 契约 Schema |
| `references/config-schema.json` | 无依赖 | 语种锁死与非目标图形保护配置 |
| `scripts/inspect_text_figure_case.py` | Python 3 + Pillow | 自动发现输入目录并盘点 `case.json`、`original.png` 尺寸、`font_rules.json`、`terms.json` 与语言策略 |
| `scripts/apply_text_and_bilingual_layout.py` | Python 3 + Pillow | 对指定 `bbox` 局部采色擦除、CJK/单位原子化折行排版、非目标像素锁死并生成 `figure.png`、`labels_check.json` 与对称 `result.json` |
| `scripts/audit_text_figure_output.py` | Python 3 + Pillow | 10 项确定性审计：错字清除、科学符号/限定保留、语种一致、无重叠越界、非目标像素不变性与零多余副产物校验 |
| `examples/` & `tests/` | pytest + Pillow | 命令行复现指南、示例 `result.json` 与全自动测试套件 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 链接 |
