# Walkthrough (`challenge-4ca18f1d`, Writing 25)

本说明演示如何运行零依赖脚本对声明领域（电化学催化与燃料电池表征合成示例库）进行案例检查与 7 件套完整性校验。

## 1. 输入预检与同源去重识别

```bash
python3 scripts/inspect_term_case.py \
  --input-json examples/declared_library/input.json
```

## 2. 验证 7 件套输出契约（12 项确定性检查）

```bash
python3 scripts/validate_term_bundle.py \
  --out-dir examples/declared_library/outputs/SYN_ECAT \
  --input-json examples/declared_library/input.json
```

预期输出 `"valid": true`、`collected_count: 4`、`pending_count: 1`、`errors: []`，并返回退出码 `0`。
