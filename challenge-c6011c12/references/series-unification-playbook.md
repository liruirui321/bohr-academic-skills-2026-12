# Scientific Figure Series Asset Reuse & Style Unification Playbook (G01)

> 本手册服务于 **科研绘图｜G01｜系列图的素材与风格统一（`challenge-c6011c12`）**，覆盖多张系列科研插图的 Style Token 提取、SVG 程序化统一样式注入、`assets_map.json` 复用图标嵌入、`terms.csv` 术语规范化、PNG 渲染核验与增量加图复用规则。

---

## 一、四大评分维度与红线要求

1. **指定对象和素材是否用对（25%）**：
   - 若案例提供 `assets_map.json` 及组件素材（如 `sample_tube.svg`、`incubator.svg`、`plate_reader.svg`），必须按映射关系和目标数量准确嵌入各图对应的阶段容器（`<g id="stage-...">` / 目标锚点区域），**严禁漏贴、错贴或私自换用不相关图标**。
   - 若某图已包含占位符框或占位标签，用对应组件 SVG 的真实图形替换/嵌入，并同步应用全局线宽与配色 token。
2. **系列图的画法、配色和字体是否统一（25%）**：
   - 从 `style.json` 读取全局视觉规范并写为可复用 `unified_style_config.json`：
     - 主/辅色板（`palette` / `colors` / `primary` / `secondary` / `accent` / `stroke` / `background`）；
     - 统一无衬线字体族（`font_family`，默认 `"Arial, Helvetica, sans-serif"`）与层级字号（标题 / 节点 / 注释）；
     - 统一线宽（`stroke_width`）、圆角（`corner_radius`）与箭头标记（`marker-end`）。
   - 若 `style.json` 未指定色板，回退至色盲友好的 Okabe-Ito 科研色板（`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#E69F00`, `#56B4E9`）。
3. **需要保留的内容是否完整准确（25%）**：
   - 系列每张图原有的科学节点数、连接线/箭头数、拓扑方向、坐标轴及非替换文本必须 **1:1 完整保留**，严禁为了“精简风格”删节点或颠倒逻辑流向。
   - 若输入含 `terms.csv`，严格按对照表同步更新系列全部图稿中的 `<text>` / `<tspan>` 术语写法；对照表未列出的科学数值、单位和限定语严禁擅改。
4. **图稿和配置是否符合交付要求（25%）**：
   - 实际输出**可编辑 SVG** +（若工具链可用或契约要求）**PNG 预览图**；
   - 输出可复用的 `unified_style_config.json`（及更新后的 `assets_map.json`）供后续新增/替换单张系列图继续沿用；
   - 在 `/app/output/result.json` 写出 `case_id` 及 `case.json` `output_contract` 规定的全部字段与相对路径。

---

## 二、SVG 程序化样式统一 vs 生图模型回退路径

- **优先路径（矢量 SVG 场景）**：只要案例输入包含 `.svg` 原稿，**必须使用 `scripts/unify_svg_series.py` 做精确 XML/DOM 级别处理**。矢量重写能 100% 保证节点零丢失、文字零乱码、线条零模糊，且产物天然可编辑。
- **回退路径（纯位图输入场景）**：若案例仅提供光栅图（`.png`/`.jpg`）且运行环境配置了生图/改图工具：
  1. 先从主参考图提取结构化的 `unified_style_config.json`（配色 HEX、字体、线宽、背景色与布局网格）；
  2. 为每张衍生图构造包含完整节点清单、箭头方向、素材对照与 Style Token 的显式生成/编辑提示词；
  3. 逐图生成后对照原图核对节点数量、文字完整度与视觉一致性，绝不编造未完成检查。

---

## 三、常见陷阱清单（10 点确定性自检）

1. `result.json` 缺少 `case_id` 或缺少 `output_contract` 指定键；
2. 仅生成指导意见，未在 `/app/output/` 写出真实 `.svg` / `.png` / `unified_style_config.json`；
3. 原图中 `<rect>` / `<circle>` / `<path>` / `<line>` / `<text>` 节点数量前后不一致（排除因嵌入组件图标带来的预期增量，主图节点零丢失）；
4. 误修改 `viewBox` 宽高比导致横版/竖版布局方向（`landscape` vs `portrait`）翻转；
5. `series_a.svg` 与 `series_b.svg` / `series_c.svg` 使用了不同的 `font-family` 或脱离 `style.json` 色板；
6. `assets_map.json` 指定的 `.svg` 图标未真正嵌入对应图稿 XML；
7. `terms.csv` 要求的规范术语替换仅在一张图落实、另一张图遗漏；
8. SVG XML 语法错误（未闭合标签或非法的 `<g>` 嵌套）；
9. 缺少可复用的 `unified_style_config.json`（导致新增第 N 张图时无法复用规则）；
10. PNG 预览图为空文件或未通过 PNG 文件头校验。
