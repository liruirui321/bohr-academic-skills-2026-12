# Citation & Reference Manager (`product-arena-03-429cc14d`, V2)

本 Skill 面向 **写作04｜参考文献与引用管理（`product-arena-03-429cc14d`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的自动路径发现、5 格式文献解析（BibTeX / RIS / EndNote `.enw` & `.xml` / CSL-JSON）、畸形 DOI/年份/页码检测、可解释去重与防误合并、正文-文献表交叉核对与 `1..N` 顺序重排、多制式自动格式化（GB/T 7714—2015 / APA 7th / IEEE / BibTeX）及零死锁输出校验。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步双语引用整理与核验协议、防误合并与离线诚实红线 |
| `README.md` | 无依赖 | 资源清单、快速调用步骤、异常恢复表 |
| `references/citation-playbook.md` | 无依赖 | 论断绑定、顺序重排、去重判据与 GB/T 7714—2015 / APA / IEEE 规范 |
| `references/format-rules.json` | 无依赖 | 机器可读文献类型标识映射、去重层级与支持状态枚举 |
| `references/config-schema.json` | 无依赖 | 配置参数 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化输出契约 Schema |
| `scripts/manage_citations.py` | Python 3.9+ stdlib | 多格式解析、畸形字段检测、去重、交叉核对、`1..N` 重排、4 制式输出与 `--emit-result` |
| `scripts/validate_citation_output.py` | Python 3.9+ stdlib | 零死锁校验器：仅致命契约/空交付/错 `case_id`/占位符 `exit 1`，其余入 `warnings` |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端使用示例（非正式案例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明） |
| `tests/test_citation_skill.py` | Python 3.9+ stdlib | 单元测试（5 格式/畸形字段/交叉核对）+ 致命与警告负向测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/manage_citations.py \
  --style gbt7714_2015_numeric \
  --out /app/work/citation_audit.json \
  --emit-result \
  --out-dir /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --audit-json /app/work/citation_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```
