# Academic Discussion Draft Hygiene (`challenge-b54a152b`, DW01)

面向 **科研写作｜讨论起草中的冗余防御性表达预防（`challenge-b54a152b`，DW01）** 的证据锚定讨论起草与防御套话预防 Skill（v2.0.0）。

## 1. M01 资源清单

| 路径 | 职责说明 |
| --- | --- |
| `SKILL.md` | 4 步隔离起草协议、自然正文交付规范与边界护栏 |
| `scripts/extract_draft_inputs.py` | 零依赖抽取器：支持路径自动发现、定量区间/边界提取、提纲三态隔离与 `--emit-result` |
| `scripts/validate_draft_output.py` | 零依赖 8 项自然正文及对称 `result.json` / 零 sidecar 校验器 |
| `references/` | `drafting-playbook.md`、`config-schema.json`、`output-schema.json` |
| `examples/` | 合成端到端复现记录 `synthetic_walkthrough_record.json` 与 `walkthrough.md` |
| `tests/test_discussion_hygiene_skill.py` | 基于 `tmp_path` 的正负向测试、空 `./input/.DS_Store` 回落测试与 Harbor 合规测试 |
| `GITHUB_URL.txt` | 公开 GitHub 作品目录链接 |

## 2. 运行与校验（Python 3.9+ 标准库）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/extract_draft_inputs.py \
  --out /app/work/extracted_draft_inputs.json

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_draft_output.py \
  --draft /app/work/draft_discussion.txt \
  --extracted /app/work/extracted_draft_inputs.json
```

本地测试：`PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/test_discussion_hygiene_skill.py`

## 3. 自查与异常处理

| 场景 | 应对策略 |
| --- | --- |
| `./input` 为空或仅含 `.DS_Store` | 自动跳过并回落至 `./materials/`，并忽略目录内 `.DS_Store` |
| 提纲含「待核实」「会不会」猜想 | 隔离至 `unverified_questions_quarantined`，严禁写入研究缺陷 |
| 证据缺失或文件损坏 | 诚实记录 `status="partial"` 与 `uncertainties`，严禁编造数值或引文 |
