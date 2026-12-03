# 合成端到端起草复现说明（`synthetic_example: true`）

> 说明：Wenyon 公开数据集仅附 `common/task-instruction.txt`、`common/output-requirements.md` 与 `cases/C01..C03/input.json`；实际测试病例与研究记录在平台 Harbor 运行时挂载。本例用合成 `P01_SYNTHETIC` 夹具真实跑通抽取与校验流程。

## 复现命令
1. 提取定量事实并隔离提纲待核实问句：
   ```bash
   python3 -B scripts/extract_draft_inputs.py --input-json <input.json> --out extracted.json
   ```
2. 校验纯正文与 8 项保真边界：
   ```bash
   python3 -B scripts/validate_draft_output.py --draft draft.txt --extracted extracted.json --input-json <input.json>
   ```

## 本例核验结果
- 已隔离提纲中无数据支撑的「教室朝向采光/季节湿度起伏」问句，未写入缺陷段；
- 完整保留 `+8.6 分 (95% CI 5.2–12.0 分, P = 0.002)`、理论笔试阴性结果（`+0.9 分, P = 0.44`）、单中心非随机及未跨校验证边界；
- 纯自然正文输出（394 字，无 JSON/表格/字数汇报），校验通过（`valid: true`）。
