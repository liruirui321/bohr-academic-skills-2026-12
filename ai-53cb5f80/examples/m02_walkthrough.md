# M02 合成示例运行复现记录（`P01_synthetic`）

> **重要声明**：`playground task download --challenge-id ai-53cb5f80` 拉取的公开数据集仅包含 `common/task-instruction.txt`、`common/output-requirements.md` 与 `cases/C01..C03/input.json`，未附带 `P01_公开开发案例.docx`。本复现记录基于明确标记的**合成计算机科学开题报告夹具**（`synthetic_example: true`）真实执行完整脚本链路生成，仅用于验证 Skill 可加载、可复现、可自检特性。

## 1. 复现输入与环境
- **输入夹具**：`P01_synthetic.docx`（SHA-256: `e6fbdc988ec39cb78eea132caa5900df66628a03b8a932de39a16552df4462eb`）
- **结构要素**：3 个一级标题、1 张作者编辑范围与只读锁定表、6 个原生批注（`EditorScript`）、5 处 `w:highlight=yellow` + 1 处 `w:shd=FFF2CC`。
- **运行时依赖**：Python 3 标准库（零第三方包）。

## 2. 复现步骤与实测输出

1. **抽取候选与上下文**：
   ```bash
   python3 scripts/extract_docx_candidates.py \
     --input-json path/to/P01_synthetic/input.json \
     --out /tmp/p01_extracted.json
   ```
   - 实测返回：`status="成功"`、`sha256_matched=true`、`candidates_count=6`、`comments_count=6`、`tables_count=1`。

2. **四闸门语境判别**：
   - `P01-1` → **应保留**（虽命中“不在于……而在于……”，但界定了长链路状态漂移研究焦点并衔接操作化定义）
   - `P01-2` → **应修改**（空洞对称+无据“里程碑式跃迁”拔高）
   - `P01-3` → **应保留**（同段三阶段顺序依赖“首先…其次…最后…”不可打乱）
   - `P01-4` → **应修改**（“显而易见”假口语标签 + “系统性、全面性、深刻性地赋能”三连同义空泛评价）
   - `P01-5` → **应保留**（“值得注意的是”后紧跟定量适用边界：`并发数不超过 16 路`、`本地推理环境`）
   - `P01-6` → **应修改**（“总而言之”收尾套话 + 违背前文 P2/P7 边界的“全面解决了所有难题”绝对化拔高）

3. **确定性 7 项自检**：
   ```bash
   python3 scripts/validate_judgment_output.py \
     --output /tmp/p01_result.json \
     --extracted /tmp/p01_extracted.json \
     --input-json path/to/P01_synthetic/input.json
   ```
   - 实测返回：退出码 `0`，`valid=true`，`checked_candidates=6`，`errors=[]`。

完整结构化输入输出与过程记录见 [m02_synthetic_run_record.json](m02_synthetic_run_record.json)。
