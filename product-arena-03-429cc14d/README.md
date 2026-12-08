# Citation & Reference Manager (`product-arena-03-429cc14d`)

本 Skill 面向 **写作04｜参考文献与引用管理（`product-arena-03-429cc14d`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的自动路径发现（`/input`、`/app/input`、`./input`、`./materials`、`.`）、多格式文献解析（BibTeX / RIS / CSL-JSON / 纯文本列表）、可解释去重与防误合并、首次出现顺序重排、正文—文末列表双向同步、多制式规范输出与论断级一致核验流程。

---

## 1. 范围与关键质量提升（v1.1.0）

- **全 stdlib 零外部依赖**：纯 Python 3.9+ 标准库运行，离线环境下不依赖网络或外部解析库；无在线库时诚实标示本地核验边界。
- **BibTeX / RIS / CSL-JSON / Plain-Text 深度解析**：完整跳过 `@comment{...}` / `@preamble{...}`，展开 `@string` 宏，支持多层嵌套花括号与 `{Cu$_{2}$O}` 化学/数学下标保真，支持多行 RIS 续行与 CSL-JSON 解析。
- **全制式首次出现顺序同步**：按文本左到右首次出现顺序统一解析并重排 `\cite{...}`、`[@...]`、`(Author, Year)`（含 `& Park` 等合作者消歧）及 `[1-3]`，生成 `updated_manuscript_text` 与 `formatted_bibliography`。
- **5 种格式与零双点排版**：输出 `gbt7714_2015_numeric`、`apa_7th_author_year`、`ieee_numeric`、`vancouver` 与 `bibtex`，消除缩写作者后的 `..` 双点缺陷，并检测 `malformed_doi` / `malformed_pages` / `missing_doi` / 悬空引用。

---

## 2. 资源清单

| 路径 | 职责说明 |
| --- | --- |
| `SKILL.md` | 5 步引用整理与核验协议、路径自动发现与离线诚实红线 |
| `README.md` | 范围、stdlib 降级说明、复现命令与质量改进概览 |
| `references/citation-playbook.md` | 论断绑定、顺序重排、去重判据与 GB/T 7714—2015 / APA / IEEE 规范 |
| `references/format-rules.json` | 文献类型标识映射、去重层级与支持状态枚举 |
| `references/config-schema.json` | 配置参数 Schema |
| `references/output-schema.json` | `result.json` 结构化输出契约 Schema |
| `scripts/manage_citations.py` | 自动发现输入、解析/去重/重排/格式化与 `--emit-result` 交付 |
| `scripts/validate_citation_output.py` | 10 项确定性校验（守恒等式、去重可解释性、顺序 `[1..N]`、溯源与诚实性） |
| `tests/test_citation_skill.py` | 单元测试、路径自发现、领域边界用例与 11 项负向完整性测试 |

---

## 3. 复现命令

```bash
# 1. 解析文献库与稿件（省略 --input-dir 时自动发现 /input, /app/input, ./input, .）
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/manage_citations.py \
  --style gbt7714_2015_numeric --out work/citation_audit.json --emit-result --out-dir output

# 2. 运行 10 项确定性输出校验（exit 0 通过）
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_citation_output.py \
  --audit-json work/citation_audit.json --out-dir output --out work/validation_report.json

# 3. 运行单元与负向测试
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q
```
