# Academic Task Boundary & Multi-Turn Routing (`challenge-7817b701`, DW03)

面向 **科研写作｜边界识别与任务切换（`challenge-7817b701`，DW03）** 的多轮子交付物路由与边界保护 Skill（v2.0.0）。

## 1. M01 资源清单

| 路径 | 职责说明 |
| --- | --- |
| `SKILL.md` | 5 步多轮边界识别、澄清门控、版本切换、局部锁死与自然交付规范 |
| `scripts/analyze_turn_boundary.py` | 零依赖多交付物边界分析器：支持路径自动发现、历史版本追踪、局部锁段提取与 `--emit-result` |
| `scripts/validate_turn_delivery.py` | 零依赖交付校验器：校验忠实译文、原样摘录、仅判断不改写、首句锁段、版本切换防串味与 `result.json` 零 sidecar |
| `references/` | `routing-and-boundary-playbook.md`、`config-schema.json`、`output-schema.json` |
| `examples/` | 100% 合成复现记录 `synthetic_walkthrough_record.json` 与 `walkthrough.md` |
| `tests/test_boundary_router_skill.py` | 基于 `tmp_path` 的全场景路由、负向护栏、空 `./input/.DS_Store` 回落与 Harbor 合规测试 |

## 2. 运行与校验（Python 3.9+ 标准库）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/analyze_turn_boundary.py \
  --out /app/work/turn_plan.json

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/validate_turn_delivery.py \
  --plan-json /app/work/turn_plan.json \
  --response-file /app/work/candidate_response.txt
```

本地测试：`PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/test_boundary_router_skill.py`

## 3. 异常与边界处理

| 场景 | 应对策略 |
| --- | --- |
| `./input` 仅含 `.DS_Store` 或为空 | 自动跳过并回落至 `./materials/` 或显式路径 |
| 复合任务或双用途 A/B 请求 | 逐交付物独立路由，原样引文/忠实译本禁止清稿 |
| 模糊追问（缺用途/版本） | 仅输出 1 句澄清问题与选项，禁止附带猜测稿 |
| 仅授权修改首句 | 其余句子写入 `locked_segments` 逐字锁死，严禁语义漂移 |
