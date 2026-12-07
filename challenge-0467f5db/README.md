# Search Coverage & Omission Analyzer (`challenge-0467f5db`, v2.0.0)

本 Skill 面向 **科研检索｜检索覆盖率与遗漏分析（`challenge-0467f5db`）**，提供零第三方 Python 依赖（Python 3.9+ 标准库）的参考集冻结、锚点文献召回、PICO 概念矩阵、跨库唯一边际贡献、前后向引文滚雪球盲区量化、语言/时间窗/预印本过滤漏检归因与高精度受控补检建议。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步检索覆盖率与遗漏审计协议及防空转/防编造红线 |
| `README.md` | 无依赖 | 资源清单、CLI 调用与异常恢复说明 |
| `references/coverage-omission-playbook.md` | 无依赖 | 参考集冻结、多级匹配、引文滚雪球与精准补检停止规则 |
| `references/miss-taxonomy.json` | 无依赖 | 机器可读 11 类漏检分类表（含语言过滤与预印本过滤漏检） |
| `references/config-schema.json` | 无依赖 | 分析器配置 Schema |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 结构化覆盖矩阵与证据溯源 Schema |
| `scripts/analyze_coverage.py` | Python 3.9+ stdlib | 盘点 JSON/JSONL/CSV/TSV/BibTeX/RIS/PDF，计算锚点召回、PICO 矩阵、跨库唯一边际贡献、1-hop 前后向滚雪球、过滤漏检归因与高精度补检查询 |
| `scripts/validate_coverage_output.py` | Python 3.9+ stdlib | 非阻塞校验器：关键契约与守恒错误 `exit 1`，V2 建议性缺项发 `warnings[]`（`exit 0`） |
| `tests/test_coverage_skill.py` | Python 3.9+ stdlib | 单元测试 + 10 项负向对抗测试 + V2 锚点/滚雪球/数据库贡献/漏检归因测试 + Harbor 合规检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |
