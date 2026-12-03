# 合成端到端复现记录说明（`synthetic_example: true`）

> 说明：Wenyon 公开数据集（`paper2arm-task-challenge-44dab433-5dbfda45@1`）仅提供 `output-contract.md` 与 `C01..C03/case.json` 入口骨架，实际测试原稿与研究记录（`materials/evidence.md`、`materials/original.txt`）于平台 Harbor 评测时挂载。因此本示例基于真实接口契约构造合成教学队列案例 `P01_SYNTHETIC` 并真实运行两套脚本留档。

## 复现命令
1. 提取锚点与候选防御性表达：
   ```bash
   python3 -B scripts/extract_manuscript_anchors.py --input-json <case.json> --out extracted.json
   ```
2. 执行 8 项契约与保真校验：
   ```bash
   python3 -B scripts/validate_cleanup_output.py --output result.json --extracted extracted.json --input-json <case.json>
   ```

## 本例核验要点
- 清理项：删去 P01「适用于所有学科/并非绝对」靶子、P02「遗传/天气」无据混杂猜测及 P03「方法粗浅/勉强提供微薄参考」空泛自贬；
- 保真项：保留 `n = 142`、`78.2% vs 64.1% (P = 0.014)`、`[1]`、焦虑阴性结果（`3.12 vs 3.19, P = 0.78`）、按课表非随机与单中心限制及下一步前瞻性计划；
- 校验输出：`valid: true`，0 错误。
