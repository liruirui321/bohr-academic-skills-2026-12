# Citation & Reference Manager (`product-arena-03-429cc14d`)

本 Skill 面向 **写作04｜参考文献与引用管理（`product-arena-03-429cc14d`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的多格式文献解析（BibTeX / RIS / JSON）、可解释去重与防误合并、首次出现顺序重排、正文—文末列表双向同步、GB/T 7714—2015 / APA / IEEE 格式输出与论断级一致核验流程，聚焦 **挂得对、编得顺、收得净、对得上** 四大核心能力。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步引用整理与核验协议、防误合并与离线诚实红线 |
| `README.md` | 无依赖 | 资源清单、快速调用步骤、异常恢复表 |
| `references/citation-playbook.md` | 无依赖 | 论断绑定、顺序重排、去重判据与 GB/T 7714—2015 / APA / IEEE 规范 |
| `references/format-rules.json` | 无依赖 | 机器可读文献类型标识映射、去重层级与支持状态枚举 |
| `references/config-schema.json` | 无依赖 | 配置参数 Schema（目标制式、去重阈值、防同名误合并开关） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化输出契约 Schema |
| `scripts/manage_citations.py` | Python 3.9+ stdlib | 解析 `.bib`/`.ris`/JSON 与稿件，执行去重、重排、悬空检测与 GB/T 7714 格式化 |
| `scripts/validate_citation_output.py` | Python 3.9+ stdlib | 10 项确定性校验：守恒等式、去重可解释性、顺序连续 `[1..N]`、双向同步、逐字溯源 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成端到端使用示例（非正式案例） |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明） |
| `tests/test_citation_skill.py` | Python 3.9+ stdlib | 单元测试 + 11 项负向完整性测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 解析文献库与稿件，执行去重、顺序重排与悬空引用审计
python3 -B /skills/weekly-skill/scripts/manage_citations.py \
  --input-dir /input \
  --style gbt7714_2015_numeric \
  --out /app/work/citation_audit.json

# 2. 基于审计结果生成同步后的稿件、规范化文献表与 /app/output/result.json

# 3. 运行 10 项确定性输出校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_citation_output.py \
  --case-json /input/case.json \
  --audit-json /app/work/citation_audit.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 同名作者的不同文献 | `doi` 不同或年份/题名差异大 | 防误合并规则自动阻断合并，保留两条独立条目 |
| 预印本与正式版并存 | `preprint_to_published_upgrade` | 合并为正式发表版信息，同时保留原 `arXiv` 别名并记录合并依据 |
| 悬空引用或未在正文出现的冗余条目 | `dangling_citation_count > 0` 或 `uncited_count > 0` | 列出 `dangling_keys` 并在 `uncertainties` 中交人工核对，严禁凭空编造文献条目 |
| 编号断档或乱序 | `[1], [3]` 缺 `[2]` 或首次出现非 `1..N` | 校验脚本拦截非连续编号，须按首次出现重排正文与文末列表 |
| 离线环境无法访问在线 DOI 库 | 无在线检索工具 | 标为 `missing_fulltext` 或 `fabricated_or_unverified` 并注明仅本地核验 |
