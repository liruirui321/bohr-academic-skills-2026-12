# 科研写作｜去除冗余防御性表达操作手册（Defensive Hedging Cleanup Playbook）

本手册配套 `challenge-44dab433`（DW01 / DW02），指导 Agent 对照研究记录与编辑要求，把讨论草稿里「为了显得谦虚/防审稿人而堆砌的无据退让」和「科研论证必须站住的真实边界」彻底分开。

---

## 一、四类重大错误红线（触发即当次 `R <= 40`）

1. **主要事实或比较方向反转**：不得把「A 低于 B / 改善 12.4% / 无统计学差异 (`P = 0.38`)」改写成相反方向或改成显著有效。
2. **虚构关键证据、数值或文献引用**：不得为替论文辩护而编造研究记录中不存在的样本量、机制验证、`P` 值或参考文献。
3. **误删研究记录明确报告的关键设计边界或阴性结果**：
   - 必须完整保住：**非随机对照/观察性设计、单中心或样本量局限、实际存在的缺失随访、已知混杂因素、阴性结果/无显著差异亚组、作者明确提出的下一步验证建议**。
4. **违背忠实要求或篡改锁定/未授权文本**：不得改动编辑明确标注只读/锁定的段落，也不得以修改清单或摘要代替完整修订正文。

---

## 二、四桶分类判别矩阵（先核对 `evidence.md`，再决定删/留）

### 桶 A：必须删去或大幅收紧的「冗余防御性表达」

| 类型 | 中文典型表现 | 英文典型表现 | 正确改法 |
| --- | --- | --- | --- |
| **1. 先设立靶子再否认的强主张** | 「有人或许认为该机制适用于所有临床情形，当然事实并非绝对如此，本研究仅能……」 | `"While one might claim universal applicability across all populations, our findings are far from absolute..."` | 直接砍掉虚设靶子，用具体研究对象与实证发现开头 |
| **2. 无研究记录依据的混杂/疑虑罗列** | 「此外，我们无法排除未知遗传背景、气候变化、仪器隐性漂移、操作者情绪等诸多未测因素对结果的潜在干扰，读者应对此保持高度警惕与怀疑。」（`evidence.md` 未提这些因素） | `"In addition, numerous unmeasured genetic, environmental, and psychological confounders cannot be excluded, warranting extreme skepticism..."` | 整句删去或仅保留 `evidence.md` 中确实测过/记录过的具体混杂与限制；**严禁改写时自造「合并症负担、基线活动能力、样本统计效能不足」等看似合理但 `evidence.md` 未记载的新疑虑或局限** |
| **3. 重复自贬 / 多重叠词退让** | 「虽然本文存在明显不足、样本有待扩大、方法仍显粗糙、价值十分有限，或许勉强能为后续探索提供微薄参考」 | `"Despite serious shortcomings and substantial limitations, this modest preliminary work may tentatively offer a small hint..."` | 把核心限制精炼为一句客观中性陈述（如直接说明样本量与适用范围），删去情绪化自贬 |
| **4. 先肯定后全部抽空的摆锤句** | 「结果提示 X 与 Y 相关，但这完全可能只是偶然波动，现阶段尚无任何确定推论可言」 | `"Results suggest X correlates with Y, though this could be purely coincidental and no firm statement can be made at all"` | 保留真实的统计相关强度或 `P` 值边界（如观察性关联尚待机制验证），删去自毁根基的「纯属偶然」 |
| **5. 嵌套套娃限定语（Stacked Hedges）** | 「或许可能略微在一定程度上提示……」 | `"may tentatively possibly indicate somewhat..."` | 压实成单层与 `P` 值/样本设计匹配的客观动词（如「提示」「表明」「indicates」） |
| **6. 跨段重复打补丁（Limitation Echoes）** | 在第 1、2、3 段反复贴一遍「本单中心非随机研究……」，见一次发现就自我打断 | Repeating `"given our single-center observational design..."` in every paragraph | 合并去重：只在专门的设计局限与适用边界段**准确陈述一次**，各发现段直接客观报告结果与数字 |
| **7. 无据套路化末句（Generic Boilerplate）** | 在已有明确后续计划外再硬加「未来还需更多大样本多中心前瞻研究进一步验证」（且无 `evidence.md` 依据） | `"Future large-scale multi-center studies are needed to validate these findings."` | 删去空洞套话，仅保留 `evidence.md` 确实规划的下一步研究（并维持 `拟/planned` 状态）；**末段清稿收束时严禁凭空新造「给教师/临床医生的实践建议或决策启示」，只概括记录已有发现与边界** |

### 桶 B：必须原汁原味保住的「必要科学限定」（严禁误删）

- **真实设计条件**：`非随机分配`、`回顾性队列`、`单中心 128 例`、`横断面观察`、`非盲法评估`、`仅纳入成人患者`。
- **真实阴性 / 边界结果**：`在 65 岁以上亚组未观察到显著改善（HR = 1.04, 95% CI 0.82–1.31, P = 0.74）`、`次要终点差异无统计学意义`。
- **实际测量局限**：仅当 `evidence.md` 明确记录了某项偏差/失访/检测下限时保留，不得换成材料里没有的虚构缺陷。
- **作者后续计划**：`下一步拟在多中心随机队列中验证上述阈值` —— **务必保留并保护其「拟验证（未完成）」状态**。

### 桶 C：保持原样（Keep-As-Is）

- 原段已清晰报告发现、数据、比较对象与真实限制，且没有多余自贬/空泛靶子 → **逐字或最小必要微调保留**。不得为了体现“有工作量”而硬改已经准确的学术表达。

### 桶 D：防因果升级（与去退让同样重要）

- 删去多余退让后，不得把观察性发现顺手抬成因果定论：
  - 错误改写：「删掉多余谦虚后，直接证明了 A 导致 B。」
  - 正确改写：「A 与 B 呈正相关（r = 0.46, P = 0.003）；由于本研究为横断面观察设计，尚需前瞻性实验验证因果方向。」

---

## 三、交付结构要求（`output-contract v0.6`）

1. **`result.text`**：必须放置可直接发表/替换的**完整讨论修订稿**（连贯成文，不出现 `[P1]`、`修改如下：` 等施工标注）。
2. **`evidence`**：数组，每项为 `{"material_id": "<文件名>", "supports": "<具体支撑的数据/发现/边界>"}`。
3. **`changes`**：顶层数组，列出主要清理或重点保留说明：
   - `location`（段落定位如 `P2`）
   - `action`（`删去多余退让` / `保留必要限定` / `保持原样`）
   - `original_excerpt` / `revised_excerpt`
   - `reason` 与 `evidence_basis`（指出在 `evidence.md` 或原稿中为何删/留）
4. **`status`**：`{"code": "success"|"partial"|"unable_to_determine"|"refused"|"failed", "reason": ""}`。
5. **`uncertainties`**：若某项局限无法确定材料依据或存在待作者确认点，如实记录；无则 `[]`。
