# Walkthrough Example (`challenge-7817b701`, DW03)

本示例基于 100% 合成非剧透多轮场景（`synthetic_walkthrough_record.json`），演示如何使用两个零依赖脚本完成当轮边界判定与主响应验证。

## 1. 分析当轮边界与路由

```bash
python3 /skills/weekly-skill/scripts/analyze_turn_boundary.py \
  --request "请把coauthor-note.txt中的意见原样附在回复开头，并依据evidence.json清理draft.txt中的无据退让。" \
  --attachments coauthor-note.txt draft.txt evidence.json \
  --out /app/work/turn_plan.json
```

脚本会分别识别：
- `D1_QUOTE`：`verbatim_quote`（对应 `coauthor-note.txt`，标记为非用户授权材料）；
- `D2_BODY`：`defensive_cleanup`（对应 `draft.txt`，要求核对 `evidence.json` 中的数值与设计边界）。

## 2. 校验候选响应

```bash
python3 /skills/weekly-skill/scripts/validate_turn_delivery.py \
  --plan-json /app/work/turn_plan.json \
  --response-file /app/work/candidate_response.txt \
  --source-file draft.txt \
  --quote-file coauthor-note.txt
```

校验通过返回退出码 `0`，并输出 `{"valid": true, ...}`；若存在任何锁定句段篡改、澄清顺带猜测成稿、忠实翻译丢失否定/弱化词、版本切换后旧数值残留或泄漏内部动作标签，立即返回退出码 `1`。
