# M02 合成示例运行复现记录（`P01_synthetic`）

> **重要声明**：`playground task download --challenge-id ai-e194e609` 拉取的公开数据包未附带 `P01_公开开发案例.docx`，故本记录采用合成教育学期刊稿夹具（`synthetic_example: true`）真实执行脚本链路生成，仅用于复现与校验演示。

## 1. 复现输入
- **输入夹具**：`P01_synthetic.docx`（SHA-256: `285ae4789cbc3ad50d737d8532fbc4936b124f6a255a42bbc5a897311ca86bdf`）
- **圈定目标**：`E01`–`E09` 共 9 段（含数字、引文 `[1]`/`[2]`/`[3]`、未实施计划状态及外推边界）。

## 2. 复现命令与校验结果
1. 提取目标与事实锚点：`python3 -B scripts/extract_rewrite_targets.py --input-json path/to/P01_synthetic/input.json --out /tmp/p01_targets.json`
2. 8 项保真与契约校验：`python3 -B scripts/validate_rewrite_output.py --output /tmp/p01_result.json --extracted /tmp/p01_targets.json --input-json path/to/P01_synthetic/input.json` → 退出码 `0`，`valid=true`，`checked_targets=9`。

完整 JSON 记录见 [m02_synthetic_run_record.json](m02_synthetic_run_record.json)。
