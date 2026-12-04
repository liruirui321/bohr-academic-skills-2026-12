# Academic Presentation Content Organizer (`challenge-20870c35`)

本 Skill 面向 **学术汇报内容组织（`challenge-20870c35`）**，提供从科研论文/材料与受约束母版模板出发，完成 **汇报目标—听众校准—叙事骨架—单页唯一主张—非重复讲稿备注—页级原文溯源—问答预演—可编辑 PPTX 与真实渲染预览** 的端到端组织与确定性校验工具链。

---

## 1. 资源清单（v1.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步学术汇报内容组织协议与模板/溯源/渲染红线 |
| `README.md` | 无依赖 | 资源清单、CLI 调用步骤、输入输出契约与异常恢复表 |
| `references/presentation-playbook.md` | 无依赖 | 组会/答辩/评审听众校准、页数时长配速、单页主张与备注去重规则、问答预演模板 |
| `references/narrative-templates.json` | 无依赖 | 按汇报场景与时长分档的结构化叙事骨架模板 |
| `references/config-schema.json` | 无依赖 | 组织器配置 Schema（备注防重复阈值、单页要点上限、渲染诚实策略） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 页级主张、证据映射、Q&A 与渲染记录契约 Schema |
| `scripts/inspect_presentation_inputs.py` | Python 3.9+ stdlib（自动探测 `python-pptx`/`pdftotext`/`soffice`/`pdftoppm`） | 盘点 `/input` 听众/时长/页数约束、母版/起手 PPTX 版式结构、论文文本图表与渲染环境 |
| `scripts/build_and_render_deck.py` | Python 3.9+（优先 `python-pptx`，回退标准库检查；探测 `soffice` + `pdftoppm`） | 依母版版式与规划生成/改写可编辑 `.pptx` 并写入讲稿备注，调用 LibreOffice + `pdftoppm` 导出真实 PDF/PNG 预览 |
| `scripts/validate_presentation_output.py` | Python 3.9+ stdlib | 10 项确定性校验：OOXML 完整性、页数约束、单页主张、讲稿与页面去重、母版版式合规、页级原文溯源、Q&A 与渲染诚实性 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_presentation_skill.py` | Python 3.9+ stdlib + `python-pptx` | 单元测试 + 10 项负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 快速调用步骤

```bash
# 1. 盘点输入约束、母版/起手 PPTX 与论文材料
python3 -B /skills/weekly-skill/scripts/inspect_presentation_inputs.py \
  --input-dir /input \
  --out /app/work/presentation_brief.json \
  --md-out /app/work/presentation_brief.md

# 2. 撰写结构化页面规划 /app/work/slide_plan.json，然后生成可编辑 PPTX 与渲染预览
python3 -B /skills/weekly-skill/scripts/build_and_render_deck.py \
  --brief /app/work/presentation_brief.json \
  --plan /app/work/slide_plan.json \
  --input-dir /input \
  --out-pptx /app/output/presentation.pptx \
  --preview-dir /app/output/previews \
  --render-report /app/work/render_report.json

# 3. 交付 /app/output/result.json 后运行 10 项确定性校验（exit 0 通过）
python3 -B /skills/weekly-skill/scripts/validate_presentation_output.py \
  --case-json /input/case.json \
  --brief-json /app/work/presentation_brief.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

---

## 3. 异常处理与边界恢复表

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 讲稿备注缺失或照抄页面要点 | `speaker_notes` 为空或词袋重叠过高 | 重写口语化过渡、数据背景与节奏提示，确保备注与页面互补不重复 |
| 论文缺图或图表分辨率不足 | 图片缺失或宽/高 `< 300px` | 在 `uncertainties` 标注缺图/低分辨率定位，严禁伪造实验图片或虚构曲线 |
| 模板版式/页数与内容冲突 | `slide_count` 越界或使用未定义母版 | 严格对齐母版 `slide_layouts[]` 与目标页数，次要细节下沉至备注或备用 Q&A 页 |
| 环境缺少 LibreOffice (`soffice`) | `shutil.which("soffice")` 为空 | 如实记录 `render_status: "renderer_unavailable"` 并写入 `uncertainties`，不伪造预览文件 |
| 公式/特殊符号在字体中缺失 | 检测到字体未安装或特殊符号替换 | 记录可用字体与替换风险于 `uncertainties`，提醒导出前人工核对公式排版 |
