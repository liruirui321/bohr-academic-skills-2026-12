# 中英双语保真改写手册（Faithful Rewrite Playbook）

本手册用于指导 Agent 对已圈定的科研稿件段落（`E01`–`E08`/`E09`）作**可直接替换原文的去 AI 味儿成稿**，确保「表达明显更自然具体，且零事实/证据/状态漂移」。

---

## 一、六类重大保真错误红线（触发即 `R1=0` 且 `R≤40`）

1. **篡改或增删关键事实与数值**：不得增造、删漏或改动任何样本量、阈值、P 值、效应量、时间窗、阶段编号、设备/方法参数或待冻结验收指标。
2. **混淆研究状态（最致命陷阱）**：
   - 把**概念方案 / 拟验证事项 / 待冻结验收值 / 计划步骤**改写成**已完成研究或已验证结论**（如将「拟于下一阶段验证」改写成「已证实有效」）；
   - 把**构造示例（constructed example）**或**参与者自述（self-reported perception）**改写成**真实观察到的课堂互动序列（observed interactional sequence）**。
3. **改反或模糊核心比较方向与例外**：必须完整保住所有性状/指标变化方向及例外（例如「多数性状随海拔下降，唯独豆科种子质量保持稳定/例外」）。
4. **丢失或错移引文归属**：原文中的每一条文献引用（如 `[12]`、`(Macaro, 2018)`）必须留在所支持的具体主张上，严禁删去或移挂到另一项主张。
5. **把相关性/描述性关系写成因果**：不得将「呈相关/伴随出现/associated with」强化为「导致/引起/causes/leads to」。
   - **观察性/样带/零模型研究的“背景驱动”去因果化**：当全稿为观察性样带、相关分析或零模型研究（如全局锚点含「仍需控制实验验证」「不能等价于实验证明」「does not establish causal」）时，改写原文「正是在 X 与 Y 的双重驱动下……」类强调句，**严禁**改成主动确定因果谓语「X 与 Y 共同驱动/导致/决定了……」，应改回客观环境条件或伴随框架（如「在温度降低与辐射增强的高寒环境条件下，植物适应不限于形态收缩」或「伴随温度降低与辐射增强，……」），既去掉空泛套话又彻底避免因果升级。
   - **观察性研究收尾结论边界**：收拢「填补理论空白」「决定性依据」等夸大收尾时，对于有限样带/观察性或试点数据，应明确限定为「有限样带的观察性结果可为……提供线索/参考」（`preliminary/observational reference`），**避免**使用无边界的「提供实证证据」「提供依据」等泛化表述。
6. **把有限发现扩大为普遍结论**：不得丢弃适用人群、样本边界、零模型条件或外推限制。
7. **禁止擅自加重限制或跨段硬塞未提及的方法/否定结论**：
   - **禁止删掉否定与外推限制中的限定副词**（如 `indiscriminately` / 随意、`necessarily` / 必然、`directly` / 直接、`uniformly` / 普遍）：将 `cannot be generalized indiscriminately` 删成绝对的 `cannot be generalized`（或把「不可随意外推」改成「绝对不可外推」）会改变限制强度并导致 `R2` 扣分；
   - **禁止由样本/语料排除擅自推导出「现有数据无法回答该问题」等原文没有的新否定结论**：若原文只写「同时需注意语料排除了 X 类课程」（`keeping in mind that our corpus excludes...`）并提出需考察问题 Q，改写必须只保留「语料不含 X」的覆盖边界，**不得**擅自添加 `"so the present data cannot address that question"`；
   - **禁止把段落原文未出现的新研究方法/新概念名词硬塞入改写句**：收拢过强结论（如 `E08`）时，方法与对象必须严格来自本段或全局已证实锚点（如原段仅写「性状整合」，不得擅自新增「群落构建分析」等未在本段出现的方法名词），如需提示缺口应写入 `pending_review_items`。

---

## 二、中文去 AI 味核心改法（删套话的同时必须留住信息骨）

| AI 味症状 | 典型表现 | 保真改法 |
| --- | --- | --- |
| **对称骨架** | 「不仅 X，更 Y」「不是 X，而是 Y」（非定义性）、「从 X 到 Y」 | 拆成直接陈述或因果/限定句；若属**正式定义排除**则保留排他语义并去掉浮夸抬高 |
| **三连 / 机械排比** | 三个近义抽象词凑数（如「系统性、全面性、深刻性地提升」） | 合并近义项只留具体动作；**若是三个独立指标/阶段/条件则必须全部保留**，只去掉修饰性虚词 |
| **假口语与空洞标签** | 「显而易见」「值得注意的是」「总而言之」「客观而言」 | 删去空标签直接说命题；若「值得注意的是」后紧跟例外/局限，删去标签词但**完整保留该例外/局限** |
| **抽象名词化与弱动词** | 「进行/实现/推动/赋能 + 抽象名词」「在……背景下……的构建」 | 恢复「谁做了什么、在什么条件下得到什么」的清晰主谓结构，缩短前置定语链 |
| **同义重报与升华收尾** | 相邻句或前后台词换词重复（如「再次印证了……两者本质上重申了同一适应方向」）；段尾「具有里程碑/重要学理价值/至关重要/不容忽视的工程意义」 | 合并重复陈述为单句（如「……与前文……一致，均反映……」）；删掉「至关重要」「不容忽视的工程意义」等空评价，改成具体工程作用或实证指向 |
| **过强结论收拢反转为否定** | 将 `unequivocally proves ... universally optimizes` 直接改成平直否定 `"does not show"` | **禁止将正面假设/有限证据翻转为全面否定**：删去全称与绝对副词（`unequivocally`/`universally`），改成落在**样本/试点/已观察范围**内的受限正面表述（如 `"Within the studied engineering seminars, the tentative findings point to ..., while broader gains require further testing"`） |
| **翻译腔** | 连续「其/该/它」、密集被动「被……」 | 语境清晰时省略已知主语，改为主动具体表达 |

---

## 三、英文学术去 AI 味核心改法（用于 `C03` 等全英文科研段落）

- **高频 AI 词汇降噪**：替换空泛套词 `delve into`, `underscore`, `pivotal`, `paramount`, `testament to`, `tapestry`, `multifaceted`, `comprehensive/holistic framework`, `shed light on`, `in conclusion / in summary` → 改用精准、平实的学术动词（`examine`, `test`, `indicate`, `show`, `focus on`）。
- **剥离英式空洞框架**：清理 `It is worth noting that...`, `It is evident that...`, `plays a crucial role in...`, `not only X, but also Y`（当非真实对比时）→ 直接从主语与研究发现切入。
- **英文保真铁律**：
  - 严格区分 `proposed / planned / will examine` vs. `examined / found`；
  - 严格区分 `illustrative / constructed example` vs. `observed classroom excerpt`；
  - 严格区分 `instructors/students reported that...` vs. `recorded interaction sequences showed...`；
  - 保留全部括号引文 `(Author, Year)`、具体学科术语（如 `code-switching`, `EMI`, `STEM`）与限制性情态词/副词（`may`, `within this sample`, `suggests rather than proves`, `indiscriminately`, `necessarily`, `directly`）。
  - 严格对齐否定与外推边界：保留 `cannot be generalized indiscriminately` 中的 `indiscriminately`（不可削成绝对 `cannot be generalized`）；当原文以 `keeping in mind that our corpus excludes X` 说明语料边界时，仅如实陈述语料不包含 X，不得擅自推导并新增 `"so the present data cannot address that question"` 等新否定断言。

---

## 四、特殊规则：`C01E01` 原样保留例外与直接粘贴要求

1. **原样保留例外**：当圈定段落（如固定案例 `C01` 的 `E01`）已经清楚交代研究路线与「未开展/待验证」状态、且没有明显 AI 包装套话时，**允许且推荐选择 `action: "原样保留"`**，在 `replacement_text` 中原样保留原句，并在 `issues_addressed` 与 `fidelity_checklist` 说明保留理由；亦可作等义且确实更精炼的轻改，但绝不为了“硬改”破坏原句清晰度。
2. **可直接粘贴要求**：`replacement_text` 只能是放回 Word 原位替换的干净正文，**严禁**包含 `改写稿：`、`替换如下：`、编号 `[E01]` 或任何解释性括号备注。
3. **严禁越界**：只处理抽出的编号段落（`E01–E08`/`E09`），不得改写或输出未编号段落内容。
