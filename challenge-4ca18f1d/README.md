# Academic Bilingual Terminology Library Curator (`challenge-4ca18f1d`, Writing 25)

面向 **科研写作｜专业领域中英术语库建设（`challenge-4ca18f1d`）** 的离线可追溯中英术语库建设、审计与维护 Skill（v2.0.0）。

## 1. M01 资源清单

| 路径 | 职责说明 |
| --- | --- |
| `SKILL.md` | 核心 5 步工作流、同源去重、待补证隔离、7 件套与 `result.json` 契约 |
| `scripts/inspect_term_case.py` | 零依赖案例检查器：支持路径自动发现、DOI/标题同源归并、待补证触发与 `--emit-result` |
| `scripts/validate_term_bundle.py` | 零依赖 12 项完整性及对称 `result.json` / 零 sidecar 校验器 |
| `references/` | `terminology-playbook.md`、`output-schema.json`、`config-schema.json` |
| `examples/declared_library/` | 合成电化学催化领域演示库（通过全部 12 项校验 exit 0） |
| `tests/test_terminology_skill.py` | 基于 `tmp_path` 的正负向测试、空 `./input/.DS_Store` 回落测试与 Harbor 合规测试 |

## 2. 运行与校验（Python 3.9+ 标准库）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/inspect_term_case.py \
  --out /app/work/case_inspection.json

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_term_bundle.py \
  --out-dir /app/output --report /app/work/validation_report.json
```

本地测试：`PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/test_terminology_skill.py`

## 3. 异常与边界策略

| 场景 | 处理方式 |
| --- | --- |
| `./input` 为空或仅含 `.DS_Store` | 自动跳过并回落至 `./materials/` 或给定路径 |
| `sources.json` 与 `source-cards/` 成对出现或同论文多入口 | 归并为同一 `work_id`，禁止重复计数 |
| 仅有摘要/笔记或离线无法获取全文 | 如实标注 `read_scope` 与 `pending_code`（`unread`/`missing`/`access_failed`），禁止编造引文 |
| 条目数低于目标数量 | 允许不足并在 `summary.md` 说明原因，严禁凑数 |
