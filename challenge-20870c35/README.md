# Academic Presentation Content Organizer (`challenge-20870c35`, v2.0)

本 Skill 面向 **学术汇报内容组织（`challenge-20870c35`）**，提供从科研论文/材料与受约束母版模板出发，完成 **听众级别与时长配额校准—叙事弧线—单页唯一主张—指标图表原文绑定—核心视觉页/Q&A备用页分流—非重复讲稿备注—可编辑 PPTX 与真实渲染预览** 的端到端组织与确定性校验工具链。

---

## 1. 资源清单（v2.0.0）

| 路径 | 运行依赖 | 职责说明 |
| --- | --- | --- |
| `SKILL.md` | 无依赖 | 5 步学术汇报内容组织协议与时长/溯源/分流/渲染红线 |
| `README.md` | 无依赖 | 资源清单、安装与调用步骤、输入输出契约、适用边界与异常恢复表 |
| `references/presentation-playbook.md` | 无依赖 | `specialist_conference` / `interdisciplinary` / `thesis_defense` / `lab_group_meeting` 配速、单页主张与备用页分流规范 |
| `references/narrative-templates.json` | 无依赖 | 4 类听众级别对应的叙事弧线（`hook_gap -> method_design -> quantitative_evidence -> ablation_limitation -> takeaway -> backup_qa`） |
| `references/config-schema.json` | 无依赖 | 组织器配置 Schema（时长预算守恒、单页要点与字符上限、禁止无据指标与防重复阈值） |
| `references/output-schema.json` | 无依赖 | `/app/output/result.json` 页级主张、时长分配、角色分流、`evidence_refs`、Q&A 与渲染记录契约 Schema |
| `scripts/inspect_presentation_inputs.py` | Python 3.9+ stdlib（自动探测 `python-pptx`/`pdftotext`/`soffice`/`pdftoppm`） | 盘点听众级别、`talk_duration_minutes`、母版版式、论文量化指标、附录/敏感性分析提示及图像/渲染环境 |
| `scripts/build_and_render_deck.py` | Python 3.9+（`python-pptx`；探测 `soffice` + `pdftoppm`） | 依母版版式生成/改写可编辑 `.pptx`（含长宽比保护、备用页标记与分流节奏备注）并调用 LibreOffice + `pdftoppm` 导出预览 |
| `scripts/validate_presentation_output.py` | Python 3.9+ stdlib | V2 确定性校验：OOXML 完整性、页数/时长预算守恒、单页唯一主张、无堆砌要点、指标与图表原文绑定、禁虚夸、备用页分流与诚实渲染 |
| `examples/synthetic_walkthrough.md` | 无依赖 | 100% 合成非泄题端到端调用示例 |
| `examples/synthetic_result_sample.json` | 无依赖 | 合成示例输出 `result.json`（仅作格式说明，非正式案例结果） |
| `tests/test_presentation_skill.py` | Python 3.9+ stdlib + `python-pptx` | 单元测试 + V2 负向完整性对抗测试 + Harbor 规范检查 |
| `GITHUB_URL.txt` | 无依赖 | 公开 GitHub 仓库目录链接 |

---

## 2. 安装与快速调用步骤

- **安装与自检**：
  ```bash
  cp -r challenge-20870c35 /skills/weekly-skill
  PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/tests/test_presentation_skill.py
  ```
- **端到端执行（工作目录 `/app/work`，产物仅写入 `/app/output`）**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/inspect_presentation_inputs.py \
    --input-dir /input --out /app/work/presentation_brief.json --md-out /app/work/presentation_brief.md

  python3 -B /skills/weekly-skill/scripts/build_and_render_deck.py \
    --brief /app/work/presentation_brief.json --plan /app/work/slide_plan.json \
    --input-dir /input --out-pptx /app/output/presentation.pptx \
    --preview-dir /app/output/previews --render-report /app/work/render_report.json

  python3 -B /skills/weekly-skill/scripts/validate_presentation_output.py \
    --case-json /input/case.json --brief-json /app/work/presentation_brief.json \
    --out-dir /app/output --out /app/work/validation_report.json
  ```

---

## 3. 适用边界与异常处理恢复表

- **适用边界**：仅基于 `/input` 本地论文、数据与母版生成可讲演示稿；不负责替代科研绘图本身或联网补造数据。

| 异常情形 | 自动识别信号 | 处置与人工接管方式 |
| --- | --- | --- |
| 讲稿备注缺失或照抄页面要点 | `speaker_notes` 为空或 Jaccard `> 0.72` | 改写口语化过渡与背景上下文，确保备注与页面互补 |
| 时长超支或单页要点堆砌 | `sum(allocated_minutes) > talk_duration_minutes` 或 `>5` 条 | 将附录/敏感性分析分流至 `backup_qa`（`allocated_minutes: 0`） |
| 无据指标或虚夸用语 | 页面数字未出现在 `/input` 语料或存在空泛夸大词 | 仅保留 `/input` 可核验数字并绑定 `evidence_refs` |
| 论文缺图或图表分辨率不足 | 预期素材缺失或图像 `< 300px` | 写入 `uncertainties[]`，严禁伪造图片或数据 |
| 环境缺少 LibreOffice (`soffice`) | `shutil.which("soffice")` 为空 | 在 `render_artifacts` 如实记录 `render_status: "renderer_unavailable"`，不污染 `uncertainties[]` 亦不降级可解案例的 `status="success"` |
