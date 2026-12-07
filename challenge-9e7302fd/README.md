# Research Methodology & Statistical Review (`challenge-9e7302fd`, v2.0.0)

本 Skill 面向 **论文质量审查｜研究方法与统计审查（`challenge-9e7302fd`）**，集成全文本句级定位（PDF 连字符修复 + PyMuPDF 兜底）、实验设计与对照/随机化/盲法/混杂审查、数据泄露/批次效应/伪重复/p-hacking 与多重校正检测、纯标准库 CSV/表格统计重算（Welch/配对 t 检验、Fisher 精确检验、样本重叠与批次混杂检验）、“未报告 vs 方法错误”分流以及非阻塞审计器。

---

## 1. 资源清单（v2.0.0）

| 路径 | 依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 4 步方法与统计审查协议、严重度标定与非阻塞审计规范 |
| `README.md` | 无依赖 | 交付清单、CLI 调用与异常处理说明 |
| `references/methodology-stats-playbook.md` | 无依赖 | 五维方法学清单、数理一致性规则、严重度矩阵与误报豁免指南 |
| `references/config-schema.json` | 无依赖 | 审查边界与数理校验开关 Schema |
| `references/output-schema.json` | 无依赖 | `result.json` 方法与统计审查输出 Schema |
| `scripts/inspect_methodology_stats.py` | Python 3.9+ stdlib（可选 `pdftotext`/`fitz`） | 提取 PDF/DOCX/CSV/TSV/JSON 句级索引，识别设计/泄露/批次/伪重复/多重检验信号，并运行数理一致性和 CSV 统计重算 |
| `scripts/audit_methodology_output.py` | Python 3.9+ stdlib | 非阻塞确定性审计：仅契约/占位符/case_id 等致命问题 `exit 1`，规范/定位/引用/数值诊断输出 `warnings[]`（`exit 0`） |
| `tests/test_methodology_skill.py` | Python 3.9+ stdlib | 单元测试：PDF/DOCX/CSV 重算、泄露/批次/伪重复检测、误报防护、缺 `case.json` 韧性与非阻塞审计测试 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 链接 |
