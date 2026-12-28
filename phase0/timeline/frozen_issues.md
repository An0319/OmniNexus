# 冻结期问题登记（判据文字 / 实现 `rules_v2-zh.7`）

> 依据 `event_definition_zh.md`「判据冻结（2026-11-28）」：冻结期内**只记不改**。
> 每条必须含：发现日期、具体条目/条文、问题描述、本轮处置。攒到解冻后一次性处理。
> 解冻条件：第三批样本采完、标完、测完之后；**修完必须重新采样，不得用第三批样本验证修复效果**。

## 冻结前已登记（非冻结期新增）

| # | 发现日期 | 条目/条文 | 问题描述 | 本轮处置 |
|---|---|---|---|---|
| F1 | 2026-11-28（冻结前） | §2.2 A / §2.3 R12 | 已发生的动作与「有执行权的未来承诺判是」谁上位未定（层级图 D1） | 不修；待用户裁决 |
| F2 | 2026-11-28 | §13 / `rulesets/zh.json` | 冻结版 `.4` 的 Z15 收窄与 R3 ②/④ 从未在代码中实现：`rulesets/zh.json` 无 carrier/data_quality 键，`zh_carrier_unverified` 只出现在 `eval_zh_rules.py`；`timeline.py` 无 carrier 闸门、无 pool/attribution，`zh_generalized_subject` 只覆盖 ① 发布主体白名单 | **阻塞**：需裁决是否允许新增实现；未改规则集、未升版本号 |

## 冻结期新增

| # | 发现日期 | 条目/条文 | 问题描述 | 本轮处置 |
|---|---|---|---|---|
| F3 | 2026-11-28 | R3 ③ 归属 | 代码无 `pool` / `attribution`，本轮不临时发明分池；③ **暂无落点，待建**。F2 的阻塞已由 `rules_v2-zh.4` 实现（Z15 + R3 ②/④）解除，F2 原文保留不改。**2026-12-09 裁决 A2**：本代际明确不做分池，`pool` / `attribution` 不产出、不计入出口前置①缺口；重开条件见 `event_definition_zh.md` §2.5.1 | 不修；本代际不做；重开条件见 §2.5.1 |
| F4 | 2026-11-28 | D1 / §2.2 A / §2.3 R12 | D1 已由用户裁决：未来承诺算事件（`future=true`）；追踪为应用层手动开关、默认关、与判定隔离。F1 关闭，原文保留不改 | 已裁决并落码；不建兑现核验/提醒 |
| F5 | 2026-11-29 | §2.3 R3 例外 / E21 / §1.3（S030、S092） | 口岸累计客流「突破 N 万人次」：C 用 R3 例外 + A 判「是」，D 用 E21/§1.3「累计统计无离散分配」判「不是」，引擎出 `insufficient_evidence` 判「说不清」。**R3 例外与 §1.3 谁优先未写** | 2026-12-09 裁决 B：**不算事件**；§1.3 分配改变优先于 R3 例外，落 `zh_cumulative_statistic` |
| F6 | 2026-11-29 | §1.3 / A2 / R12（S078） | 个人社交平台自述离职：C 判「是」（职权转移），D 判「不是」（非机构公告/任免记录、交接未完成）。**个人自述能否构成具名承担者的已完成人事动作，未写** | 2026-12-09 裁决 B：**不算**，等机构公告/任免记录；落 `zh_personal_self_report` |
| F7 | 2026-11-29 | R1 / E17（S031） | 「明日将发布」同时命中 R1（未来）与 E17（技术发布无分配改变），两条均判「不是」，但**两条同时命中时无主次**；若有登记/批复的同类发布，结论可能分叉 | 2026-12-09 裁决 A + 护栏：**不按「将/明日」一刀切**；保留 `.5` 版具名正式未来承诺仍算事件，只挡媒体预告式未发生；沿用 `zh_future_not_happened` |
| F8 | 2026-11-29 | §1.3（S072） | 隧道「贯通」等在建工程中间节点：双方均判「不是」，但都依赖「未投产/投运」的隐含推理；**§1.3 未明确列工程节点** | 2026-12-09 裁决 A：**中间节点不算**（贯通/封顶/架梁/试运行），投产/投运/通车/验收才算；落 `zh_engineering_milestone` |
| F9 | 2026-11-29 | §1.3 / §4.2（S056、S083） | SK 海力士人均绩效奖金计提/预测：C 判「不是」（媒体转述/预测），D 判「是」（具名+批次+数值）；引擎分别「不是」/「说不清」。**人均奖金是否属资源分配未写** | 2026-12-09 裁决 B：**不算**；只收公司公告的「总额+决议」；落 `zh_percapita_bonus` |
| F10 | 2026-11-29 | E07 例外（S067） | 输变电工程「开工建设 + 核准总投资 72 亿元」：C 判「不是」（活动类），D 判「是」（E07 例外）。**E07 例外是否含「核准总投资」未写** | 2026-12-09 裁决 B：**开工+核准总投资不算**；只有核准/批复文号才算；落 `zh_groundbreaking_no_approval` |
| F11 | 2026-11-29 | R2 / §1.3（S038） | 互换便利「实际投放金额已超 1/3」：C 判「是」（资金投放），D 判「不是」（进度型汇总）。**进度型资金投放与离散分配动作的边界未写** | 2026-12-09 裁决 B：**进度型不算**；只收首次启动/单笔投放/额度获批；落 `zh_progress_aggregate` |
| F12 | 2026-11-29 | `rulesets/zh.json` 的 `actions` / `reject_codes`（实现层） | **实现修正，不涉及判据文字改动。** ① 补动作词：`发射成功`、`并网发电`、`拦截`、`摧毁`、`上线国家超算`、`票房破亿`、`进入紧急状态`、`立标准`、`定标尺`；**不补** S072「贯通」、S075「通过鉴定」。② 出口变更：`unparsed_action` 由 `insufficient_evidence`（说不清）改为 `not_an_event`（不是）；`unparsed_subject` 不动。92 条上弃权 33→0，三态 46 是 / 46 不是 / 0 说不清；S030/S092/S083 因出口变更落「不是」，属出口结果、非裁决。**补词后暴露主体抽取杂质**：S007 主体含未闭合引号、S042 含「全容量」、S065 主体为「为氢能」、S068 含原因从句、S076 含「称」；本轮不修。 | 已实施；版本 `rules_v2-zh.5`，判据文字仍 `.4` |
| F13 | 2026-12-01 | `zh_fresh_20261130_rolling`（E/F 标注） | E/F 一致率 **76.47%**（104/136，32 条分歧）；分歧集中于程序性公告 11 条、宏观统计 6 条、拟议/方案类 4 条。显著低于 `zh_fresh_20261129` 的 89.13%，原因是后者巨潮 0 条、未覆盖公告类。**该批准确率（对 E 62.50% / 对 F 61.03%）不得对外引用，因金标本身分裂。** | 只登记；不改判据 |

## 2026-12-01 三条体裁裁决（当前裁决，非永久定义）

> 性质：**当前裁决，非永久定义**，不是永久定义。裁决日 2026-12-01，裁决人：作者（用户）。
> 三条都已写进判据正文 §7.1，并落到 `rules_v2-zh.6`；本批 136 条已看过，**不得用于验证这三条的效果**。

| # | 裁决 | 用户原话（照录） | 性质 |
|---|---|---|---|
| R1 | 程序性公告 → 不是；已完成状态改变按实质判 | 「以发布本身为内容、不含决定动作的公告，是记账不是事件。」「若提示性公告实际披露了已完成的状态改变（如控制权转让已完成），按实质判，不因文种豁免。」 | 当前裁决，非永久定义 |
| R2 | 拟议 / 方案类 → 是（D1 延伸适用） | 「依据是已有 D1（具名主体的未来承诺算事件），公告比口头更硬。」「若拟议后续被否决/撤回/终止，是『事件未发生』，但『披露已发生』这一事实独立存在，两者不得合并。」 | 当前裁决，非永久定义 |
| R3 | 统计发布 → 不是；决定仍判是 | 「主体是记账人（测算并公布）而非当事人（作出决定）的，不算事件。」「央行利率决议、监管新规发布等有主体的决定仍判是。」 | 当前裁决，非永久定义 |

**推翻条件**：三条各自的推翻条件写在 §7.1.1–§7.1.3；任何一条被推翻时，必须同时改判据正文与规则集，并升版本号。

## 2026-12-02 §7.1.4 标题命题完整度 + 组 1/3 实现修正（`rules_v2-zh.7`）

> 性质：冻结期内的授权改动；本批 `zh_fresh_20261201`（127 条）**只用于确认改动生效**，不用于声称「修好了」；真正确认等下一批新样本。

| # | 发现日期 | 条目/条文 | 问题描述 | 本轮处置 |
|---|---|---|---|---|
| F14 | 2026-12-02 | §7.1.4 / §7.1.1 | 程序性公告「反例过宽」：`decision_pattern` 含 回购/收到/取得 等动作词，「回购进展公告」「收到民事判决书」这类只有文种外壳的标题因命中 decision+matter 被放行。按作者 2026-11-28 原话（文件名中的另一个文件要先找前置文件、费时）补「标题命题完整度」：只给文种/进展/提示/情况/名单/摘要/收到文书而未写结果的判不是；含结果（判赔/已完成过户/具体金额比例）的按实质判。工程名 `proposition_complete`，不与 `view.self_contained` 混用。 | 已实施；判据 §7.1.4，规则集 `rules_v2-zh.7` |
| F15 | 2026-12-02 | `rulesets/zh.json` filters / `statistical_release` / `action_negation`（实现层） | **实现修正，不涉及判据文字改动。** 组 1 补过滤器词形：会谈/发布会/嘉年华启动、据悉/消息人士、研究所所长、南向资金净买入/净卖出、工信部统计口径、表态、供应偏紧；组 3 补语义与否定：资料改为、开庭/不认罪、未与…合作、薄合作；`detect_action` 增否定前置守卫（`未/不/没/无/非` 紧邻时跳过正向动作词）。全部为开放集，未命中回退。 | 已实施；版本 `rules_v2-zh.7`，新增 5 个拒绝码 |
| F16 | 2026-12-09 | F3 / 分池 / §2.5 | 作者裁决 A2：**本代际移出分池**（主表 `primary` / 待选区 `pending`），不产出 `pool` / `attribution`。文档保留历史三档池描述，按 `event_definition_zh.md` §2.5.1 阅读；`is_event` 判定线不动。 | 已裁决并落文档；规则集版本号不变；重开条件见 §2.5.1 |

## 2026-12-09 七条歧义裁决（F5–F11，`rules_v2-zh.8`）

> 性质：冻结期内的授权改动。作者逐条二选一裁决；本节是修订登记，含版本、改动项与如实尝试次数。
> 判据正文落点：`event_definition_zh.md` §14、§1.3、R1、R3 就地加注。
> 验证限制：F5–F11 是在 `zh_fresh_20261129`（92 条）上发现的，**该批不得用于声称「修好了」**；它只用于观察改动前后变化，真正确认等下一批新样本。

| # | 裁决 | 实现落点 | 92 条上的变化（仅观察） |
|---|---|---|---|
| F5 | B：口岸累计客流「突破 N 万人次」不算 | `zh_cumulative_statistic` | S030、S092 拒绝码显式化，均为「不是」 |
| F6 | B：个人社交平台自述离职不算 | `zh_personal_self_report` | S078 由「是」翻「不是」 |
| F7 | A + 护栏：不一刀切；保留具名正式未来承诺 | 沿用 `zh_future_not_happened` + `future_commitment_candidate` | S031 仍「不是」 |
| F8 | A：工程中间节点不算，投产/投运/通车/验收才算 | `zh_engineering_milestone` | S072 拒绝码显式化，仍「不是」 |
| F9 | B：人均绩效奖金不算，只收公告的总额+决议 | `zh_percapita_bonus` | S056、S083 拒绝码显式化，仍「不是」 |
| F10 | B：开工+核准总投资不算，只收核准/批复文号 | `zh_groundbreaking_no_approval` | S067 由「是」翻「不是」 |
| F11 | B：进度型投放不算，只收首次/单笔/额度获批 | `zh_progress_aggregate` | S038 拒绝码显式化，仍「不是」 |

**修订登记（R6）**：

- 版本：`rules_v2-zh.7` → `rules_v2-zh.8`（`rulesets/zh.json`）。
- 改动项：新增 6 个过滤器与 6 个拒绝码（F5/F6/F8/F9/F10/F11）；F7 不新增词表，沿用既有未来态路径；未改 `chains/*.yaml` judgement、`chains/project_budget.json`、任何 `*.record.runs.jsonl`。
- 尝试次数（如实计）：**本组历史累计 1 次**（本次首轮落码）；**本轮 1 次**。未做二次调参。
- 引擎未改一行：六条均写成规则集 `filters` 数据，`timeline.py` 不动（符合 R24）。
- 测试：`python -m unittest phase0.timeline.test_ruleset_zh -v` → 53 passed（新增 `SevenRulings20261209Test` 13 条，含各裁决反例）。
- 回归：`zh_samples` 80 条改动前后完全一致（严格 66/80、折叠 70/80、判了 66/78）；92 条在 labels_c / labels_d 上一致数均不变（63/92、65/92），仅 S067、S078 两条 `is_event` 翻转且两套标注方向相反、净额抵消。

## 2026-12-13 双标采样冻结指纹（A 线：作者 + 独立模型）

> 性质：本批采样的冻结登记，不改判据、不改规则集。作者决定双标走 A 线：作者本人 + 一个独立模型。（口径：本段数值为 2026-12-13 冻结时工作区原始字节口径的历史登记，保留不改；现行 git blob LF 值见文末。）
> 冻结时刻：2026-12-13T08:04:06Z（UTC）。

| 冻结对象 | SHA-256 |
|---|---|
| `phase0/timeline/event_definition_zh.md` | `34784C61496ADDE367A30CD8B75624567896D2B38102A5914FE35A63CE5C6F52` |
| `phase0/timeline/rulesets/zh.json` | `EC6A88D1776DC633F8C0E99C8D001D608BAD1DC05CB45F0CA78DA639BB3D8113` |

**样本批次**：`phase0/timeline/zh_fresh_20261213/`

- `items.json` SHA-256：`3a68e8ecfa50cdb8b0858d2ea6693d394e8fbaa590443512f1f92294cedda7a1`
- 条数：**95**；ID `S001`–`S095`；采样窗口 `2026-12-12T08:04:06Z` → `2026-12-13T08:04:06Z`（rolling 24h at collection，`target 0`，未随机抽样）。
- 覆盖：`eastmoney_news` 44 条（12-13 04:23–07:55Z）、`google_news_zh` 24 条（12-12 13:49–12-13 07:56Z）、`kr36` 27 条（12-12 10:00–12-13 08:00Z）。`cninfo` 抓到 30 条但全部在窗口外；`sina_roll` 返回 0；`wallstreetcn` DNS 解析失败。**本批只覆盖各源最新一批的时段，不是全天样本，不得外推为全天比例。**
- 去重：去重前 106 → 去重后 95（合并 11），沿用规则集 `dedupe` 参数；`engine_results_included=false`。

**盲标材料（均在本批目录）**：

| 文件 | 给谁 | 内容边界 |
|---|---|---|
| `blind_packet.md` | 第二标注者（独立模型） | 判据正文摘编 + 样本清单 + 输出格式；不含过滤器清单 / 问题账争论 / 历史逐条标注 / 分数 |
| `blind_items.json` | 第二标注者 | 仅 `id` / `title` / `source` / `published_at_utc`；无正文、无标签；SHA-256 `a52a9dfd9670e113b54c61782bd3bc9aa1b0c57c4f0413c4992d1af8e9768478` |
| `labels_second_annotator_blank.json` | 第二标注者 | 95 条空表，`is_event` / `reason` 待填 |
| `labels_author_blank.json` | 作者 | 95 条空表，结构与外部一致，便于同一脚本对齐 |
| `author_sheet.md` | 作者 | 便于人工阅读的空表（Markdown） |

**回流路径**：

1. 外部返回 `labels_second_annotator.json`；作者填 `labels_author.json`（由 `labels_author_blank.json` 另存）。
2. 两份标签分别过 `python phase0/timeline/normalize_labels.py --labels <file> --items phase0/timeline/zh_fresh_20261213/items.json --strict`，核对 ID 全覆盖、无重复、三态取值合法。
3. 一致率与 κ：`python phase0/timeline/agreement_kappa.py --a phase0/timeline/zh_fresh_20261213/labels_author.json --b phase0/timeline/zh_fresh_20261213/labels_second_annotator.json`；需要二态折叠时另跑 `--fold-unsure` 并并列标注。
4. **隔离**：两套标签在回收前互不可见；样本 `id` 必须逐条对齐（缺条 / 多条由 `normalize_labels.py` 与 `agreement_kappa.py` 以退出码 2 报出，不得静默补齐）。
5. 本批只回答「这是不是事件」；不得用它验证 F5–F11 或任何判据改动的效果——它是新样本，但双标材料本身已包含这些裁决，只能用于一致性检验。

## 2026-12-27 判据正文指纹补记（`event_definition_zh.md` §12.5.5 文字修订）

> 性质：只增不改——上方 2026-12-13 冻结段原文（含旧指纹）保留不动；本节追加在文末。（口径：本节数值为 2026-12-27 当时工作区原始字节口径的历史登记，保留不改；现行 git blob LF 值见文末。）

| 冻结对象 | 当时记录值（2026-12-27 工作区字节实算，历史保留；现行值见文末统一口径段） |
|---|---|
| `phase0/timeline/event_definition_zh.md` | `9671418D77A6747E2F0C121EB37164AE3AA57E93F4E2A9AC860F8B484AEA2E97` |
| `phase0/timeline/rulesets/zh.json` | `EC6A88D1776DC633F8C0E99C8D001D608BAD1DC05CB45F0CA78DA639BB3D8113` |

- **旧记录值与新值**：`event_definition_zh.md` 旧记录值（2026-12-13 冻结登记，上方原表保留）为 `34784C61496ADDE367A30CD8B75624567896D2B38102A5914FE35A63CE5C6F52`，现行为 `9671418D77A6747E2F0C121EB37164AE3AA57E93F4E2A9AC860F8B484AEA2E97`；`rulesets/zh.json` 仍为 `EC6A88D1776DC633F8C0E99C8D001D608BAD1DC05CB45F0CA78DA639BB3D8113`（未变）。
- **变更原因**：提交 `2afbde7`（提交对象时间 2026-12-27T20:35:44+09:00，「fix: split English regression lock scope + docs: sync coverage」）只改动了 `event_definition_zh.md` §12.5.5 中英文回归口径一行（第 1029 行）的文字——由「同日英文 97 条回归 `tests/run_ruleset_regression.py` 仍输出 `[OK] 97 条英文判定与改造前逐条一致`。」改为「英文回归锁 `tests/run_ruleset_regression.py` 的实际口径：85 条自证样本（正文即标题，自动比对）+ 6 条本机正文样本（正文可得时参与比对，不可得时跳过、不算失败）+ 6 条明示剔除（正文永久缺失，剔除名单与原因见 `tests/fixtures/timeline_en_scope.json`）。」判据条文、规则集、引擎均未动。
- **差异核实（A 级）**：逐行比对 `e4b516b` 版本与当前文件，唯一不同行为第 1029 行；将 `e4b516b` 版本按当前工作区行尾布局还原后 SHA-256 = `34784C61496ADDE367A30CD8B75624567896D2B38102A5914FE35A63CE5C6F52`，与旧记录逐字符相同；当前工作区文件实算 SHA-256 = `9671418D77A6747E2F0C121EB37164AE3AA57E93F4E2A9AC860F8B484AEA2E97`。
- **旧指纹作废原因**：旧值对应 2026-12-13 冻结时的文件字节；上述一行文字修订后工作区字节已变，旧值不能再用于核验现行 `event_definition_zh.md`（旧值只作 2026-12-13 冻结时的历史登记保留，不回改）。判据内容未动；本节为同一路径的最新登记值。

## 2026-12-27 规则集指纹补记（`rulesets/zh.json` 重构与本日判据对齐修正）

> 性质：只增不改——上方 2026-12-13 冻结段与 2026-12-27 判据正文补记原文（含旧指纹）保留不动；本节追加在文末。（口径：本节数值为 2026-12-27 当时工作区原始字节口径的历史登记，保留不改；现行 git blob LF 值见文末。）

| 冻结对象 | 当时记录值（2026-12-27 工作区字节实算，历史保留；现行值见文末统一口径段） |
|---|---|
| `phase0/timeline/rulesets/zh.json` | `20C605C82BD795AD3AB6561F442C82455364CA289AA34B9D7418FC8CEF9C95DC` |
| `phase0/timeline/event_definition_zh.md` | `9671418D77A6747E2F0C121EB37164AE3AA57E93F4E2A9AC860F8B484AEA2E97` |

- **旧记录值与新值**：`rulesets/zh.json` 旧记录值（2026-12-27 判据正文补记，上方原表保留）为 `EC6A88D1776DC633F8C0E99C8D001D608BAD1DC05CB45F0CA78DA639BB3D8113`，现行为 `20C605C82BD795AD3AB6561F442C82455364CA289AA34B9D7418FC8CEF9C95DC`；`event_definition_zh.md` 仍为 `9671418D77A6747E2F0C121EB37164AE3AA57E93F4E2A9AC860F8B484AEA2E97`（未变）。
- **变更原因**：① 提交 `443d07f`（提交对象时间 2026-12-27T22:12:10+09:00）把中文判据字面量迁入规则集，`zh.json` 新增 schema 字段，判定行为零变化（92 条复算差异 0，见 `data/ruleset_regression_diff.json` `REV-2026-12-27-zh-ruleset-literals`）；② 提交 `4b1a572`（提交对象时间 2026-12-27T22:38:32+09:00）按判据正本修词表与过滤器（动作词表补「销售」、主体跳过月份前缀、`zh_third_party_commentary` 覆盖「X评」、`doc_form_pattern` 排除「报告会/作专题报告」），同步 3 条样本期望值；判据正文与引擎未改。
- **差异核实（A 级）**：`python tests/check_ruleset_samples.py`、`python tests/run_ruleset_regression.py`、`python -m unittest phase0.timeline.test_ruleset_zh`、`python tests/check_cell_ledger.py`、`python tests/run_ruleset_regression.py --verify-registry` 退出码均为 0；本段为当时工作区字节口径的历史记录，现已统一为 git blob LF 口径（见文末），不再维护两套口径。
- **旧指纹作废原因**：旧值对应 2026-12-13 冻结时的文件字节；`443d07f` 迁入字面量、`4b1a572` 修词表后工作区字节已变，旧值不能再用于核验现行 `rulesets/zh.json`（旧值只作历史登记保留，不回改）。

## 2026-12-27 指纹口径统一（唯一口径：git blob 字节 LF 的 SHA-256）

> 性质：只增不改——上方各段数值原样保留，本节不修改任何历史数字；本节是后续指纹核验的唯一口径说明与现行登记值。

- **唯一口径**：本文件所有判据正文与规则集指纹，统一按 **git blob 字节（LF）的 SHA-256** 登记与复算。工作区文件先做 `CRLF→LF` 归一（等价于 git 对象里的 blob 字节），不采用工作区原始字节哈希；换机、换行尾设置均可复算。校验命令见 `docs/样本外评测流程.md` 第 4.4 节，机器登记见 `data/ruleset_regression_diff.json` 的 `hash_basis`。
- **历史值口径说明**：2026-12-13 冻结段与 2026-12-27 两个补记段的数值是当时按工作区原始字节实算的历史登记（`34784C61…C6F52`、`EC6A88D1…3D8113`、`9671418D…A2E97`、`20C605C8…C95DC`），保留不改；其登记口径为「工作区字节」，不再是现行核验口径，也不得与本节 LF 值混用。
- **现行登记值（2026-12-27 git blob LF 口径实算）**：

| 冻结对象 | 现行 SHA-256（git blob LF 口径） |
|---|---|
| `phase0/timeline/event_definition_zh.md` | `9ED6FC818AE8C5E1F76D1D6DC41E6E15B870A5BF8A1F6A10DB8565782503CD44` |
| `phase0/timeline/rulesets/zh.json` | `207728D4CBC4835C5002DEC20AB5A34E90847086D1EED6C51ECD2C927BFE36D0` |

## 2026-12-28 北交所公告接入实测暴露的判据缺口（F17–F21）

> 性质：冻结期只登记不改。**本次未改判据、未改 `rulesets/*.json`、未改引擎，不影响已冻结批次的任何结论。**
> 来源：提交 `eb44d1a` 北交所公告接入实测（2026-12-22 → 2026-12-25，50 条公告，10 条入表、40 条拒绝）。实测产物在 `phase0/timeline/out/bse_probe_20261228/`（`out/` 已被 `.gitignore` 排除、不入库、仅本地留存）；下面逐条抄录标题与计数，可凭公开北交所接口与当前规则集复算。
> 冻结依据与解冻条件见本文件开头：冻结期内只记不改；解冻后修完必须重新采样，不得用旧批次验证修复效果。

| # | 发现日期 | 条目/条文 | 问题描述 | 本轮处置 |
|---|---|---|---|---|
| F17 | 2026-12-28 | `filters` / `zh_trend_or_evaluation`（R11） | 过滤词表含「风险提示」且 `unless_patterns` 只放行带数值的标题，误伤实质监管事件：`[临时公告]凯大催化:关于公司收到中国证券监督管理委员会立案告知书暨风险提示的公告` 因「风险提示」被判不是，而「收到立案告知书」是实质监管动作。**漏判实质事件，本组优先级最高。** | 只登记；不改判据/规则集 |
| F18 | 2026-12-28 | `procedural_disclosure.decision_pattern` / `matter_pattern`（§7.1.4） | `decision_pattern` 有「收购」无「购买」，缺「担保」「委托理财」「关联交易」；`matter_pattern` 有「资产/交易」却因 decision 未命中而落回程序性拒绝。「子公司购买资产暨关联交易」「预计担保额度」「委托理财」「日常性关联交易」均被误拒；`matter_pattern` 缺「高管/高级管理人员」，致「高管离任公告」被误拒。 | 只登记；不改判据/规则集 |
| F19 | 2026-12-28 | `detect_action` 动作抽取（`timeline.py`）与 `action_patterns` | `[临时公告]` / `[券商公告]` 前缀劫持动作抽取：`detect_action` 按位置最早者胜，前缀里的「公告」早于真正动作词。实测「监事任命公告」去前缀为 `personnel`、带前缀为 `publication`；「完成工商变更登记并取得营业执照」去前缀为 `registration`、带前缀为 `publication`。本批 10 条入表事件中 **4 条**（非委托描述中的 6 条，见下文核实说明）动作落成 `publication`。 | 只登记；不改判据/规则集/引擎 |
| F20 | 2026-12-28 | `subject` 抽取 / `extract_subject`（`timeline.py`）与 `fetch_bse` 适配器 | 主体抽取不适配交易所标题格式：不给 `subject_hint` 时，50 条中 4 条 `unparsed_subject`、3 条主体被抽成「向不特定合格投资者公开」（公司名+冒号前缀未被正确处理）；7 条 `[临时公告]` 前缀条目全部抽不出主体。当前靠适配器注入 `subject_hint=companyName` 兜底——**这是绕过，不是适配**，不代表问题已修。 | 只登记；不改判据/规则集/引擎；适配器注入保留现状并明示为临时兜底 |
| F21 | 2026-12-28 | `proposal_disclosure.marker_pattern` / 判定顺序（§1.3、§7.1.4） | 「…调整募集资金投资项目拟投入募集资金金额的核查意见」因含「拟」被当作 `proposal` 事件入表；中介机构核查意见按 §1.3 第 2 条、§7.1.4 属观察项、不是事件。**疑似实现与已声明口径不一致（见下文约定三专项说明）。** | 只登记；不改判据/规则集/引擎 |

### F17–F21 逐条证据、现状与解冻后落点

**F17 `zh_trend_or_evaluation` 误伤监管类公告**

- **性质**：过滤词表覆盖缺口（R11 评价性谓词排除被含「风险提示」的监管标题触发）。
- **实测证据（A 级，本地实测产物 `phase0/timeline/out/bse_probe_20261228/events.json` 的 `rejects`）**：`[临时公告]凯大催化:关于公司收到中国证券监督管理委员会立案告知书暨风险提示的公告` → 拒绝码 `zh_trend_or_evaluation`；同批 `reject_reasons` 中该码仅此 1 条。官方 URL：`https://www.bse.cn/disclosure/2026/2026-12-25/a3c768af60ec46c48bdec7b30bbadd4e.pdf`。
- **影响**：实质监管事件（收到立案告知书）被当趋势/评价类拒绝，漏判且拒绝码误导；同批 10 条入表变 9 条。
- **解冻后要动哪一处**：`phase0/timeline/rulesets/zh.json` 的 `filters` 中 `key="zh_trend_or_evaluation"` 的 `unless_patterns`（放行「立案/处罚/决定书/告知书/冻结」等实质监管动作），或调整该过滤器匹配顺序；不动判据正文 R11 的原则句。
- **翻案条件**：若新样本证明「风险提示」在监管公告中一律只作提示外壳、不伴随实质动作，可维持现判；出现本案同类样本即须修词表。
- **现状**：仅登记；规则集版本仍为 `rules_v2-zh.8`，`rulesets/zh.json` 未改。

**F18 `procedural_disclosure` 词表覆盖不足**

- **性质**：词表覆盖缺口（§7.1.4 明确「实现里的词表是开放集，未命中一律回退；扩充词表属实现维护，不算改判据」）。
- **实测证据（A 级）**：`rejects` 中被 `zh_procedural_disclosure` 拒绝的标题含：
  - `[临时公告]倍格生态:子公司购买资产暨关联交易的公告`（有「资产/交易」matter，无「购买」decision）；
  - `[临时公告]倍格生态:关于对子公司预计担保额度的公告`（无「担保」decision）；
  - `[临时公告]倍格生态:委托理财的公告`（无「委托理财」decision）；
  - `[临时公告]倍格生态:关于预计2027年日常性关联交易的公告` / `[临时公告]天广实:关于预计2027年日常性关联交易的公告`（无「关联交易」decision）；
  - `[临时公告]天广实:高管离任公告`（decision 命中「离任」，matter 缺「高管/高级管理人员」）。
  当前 `decision_pattern` 原文含「收购」但不含「购买」「担保」「委托理财」「关联交易」；`matter_pattern` 含「董事|监事|总裁|总经理|董事长|子公司…」但不含「高管」「高级管理人员」。
- **影响**：实质经营类/人事类公告被误判程序性拒绝，监管/收购/担保/理财/关联交易与高管变动缺口集中。
- **解冻后要动哪一处**：`phase0/timeline/rulesets/zh.json` 的 `procedural_disclosure.decision_pattern` 与 `procedural_disclosure.matter_pattern`（补齐词形）；需同时复核新词形不会放行 F14 已收窄的「回购进展公告」类命题不完整标题，并补正反例样本。
- **翻案条件**：若新样本显示上述词形仍以「进展/提示/名单」等外壳出现而无结果，应按 §7.1.4 命题完整度判不是，不得只因补词放行。
- **现状**：仅登记；规则集未改。

**F19 `[临时公告]` / `[券商公告]` 前缀劫持动作抽取**

- **性质**：实现抽取缺陷（动作锚点在带交易所前缀的标题上被前缀中的文种词抢占）。
- **实测证据（A 级）**：
  - `[临时公告]倍格生态:监事任命公告`：完整标题 `detect_action` → `publication`（命中前缀「公告」），去掉 `[临时公告]倍格生态:` 前缀后 → `personnel`；
  - `[临时公告]海希通讯:关于公司及下属公司完成工商变更登记并取得营业执照的公告`：完整标题 → `publication`，去前缀后 → `registration`；
  - 本批 10 条入表事件逐条复核动作分布：`publication` **4 条**、`funding` 3 条、`proposal` 3 条。委托描述中的「6 条」在 `events.json` 中未复现，记录实测值 4 条（凯大催化、海希通讯、倍格生态×2）；差异原因未核实，不按 6 条落账。
  - 同批 `[临时公告]` / `[券商公告]` 前缀条目共 7 条（4 条 publication + 3 条 proposal，后者由 `拟` 覆盖为 proposal，非前缀直接所致）。
- **影响**：入表事件的 `action` 与 `action_text` 失真，下游按动作聚合/检索/统计会被文种词污染；关键词「公告」被当成动作锚点也影响主体抽取右边界。
- **解冻后要动哪一处**：`phase0/timeline/timeline.py` 的 `detect_action`（或 `build_event` 取标题做判定前按规则集可配置的交易所前缀规则剥离 `[临时公告]` / `[券商公告]` 与「公司名:」前缀——前缀式样应落在规则集数据，不写死在引擎，符合 R24）；同时评估 `action_patterns` 中 `publication` 的「公告」是否只应匹配文种尾部而非任意位置。涉及引擎改动，须走解冻后的授权与修订登记。
- **翻案条件**：若交易所前缀被判定为标题合法组成部分且不影响语义，可只在展示层保留；但动作锚点被前缀抢占的实测事实仍需处理。
- **现状**：仅登记；引擎与规则集均未改。

**F20 主体抽取不适配交易所标题格式（适配器注入是绕过）**

- **性质**：实现抽取能力缺口（引擎主体抽取不适配 `[临时公告]公司名:…` 格式）；当前兜底是适配器注入 `subject_hint`，**属绕过不是适配**。
- **实测证据（A 级）**：以 `raw_items.json` 去掉 `subject_hint` 后重跑 `build_event`：
  - 入表事件从 10 条降为 3 条；
  - 4 条 `unparsed_subject`：凯大催化、海希通讯、倍格生态（监事任命）、倍格生态（续聘）；
  - 3 条主体被抽成「向不特定合格投资者公开」（九目化学三条，`extract_subject` 返回非空但公司名+冒号前缀未被正确处理）；
  - 7 条 `[临时公告]` 前缀条目全部 `extract_subject(...) → None`（另 3 条因 `future_candidate` 映射为 `zh_future_not_happened` 拒绝码）。
  - 现状 `fetch_bse` 第 850 行 `"subject_hint": sec or None` 注入 `companyName`，把上述 7 条掩盖为正常入表，并让 3 条错主体变成正确主体。
- **影响**：任何不经 `fetch_bse` 注入 `subject_hint` 的北交所条目（或同类交易所格式）会直接掉出事件表或主体错成「向不特定合格投资者公开」；现有入表数字依赖兜底，不能据此认为主体抽取已适配。
- **解冻后要动哪一处**：`phase0/timeline/rulesets/zh.json` 的 `subject` 配置（`anchor_prefix` / `split` / `anchor_skip` / `strip_chars` 等，使之能剥离交易所前缀与公司名冒号格式），必要时评估 `timeline.py` 的 `extract_subject`；适配器 `fetch_bse` 的 `subject_hint` 仅作过渡并标注到期拆除条件。
- **翻案条件**：若正式口径允许数据源适配器提供主体、且主体抽取不再作为引擎能力考核，可保留注入并文档化；在此之前不得宣称适配完成。
- **现状**：仅登记；规则集与引擎未改；`fetch_bse` 注入保留。

**F21 `proposal_disclosure` 边界：核查意见因「拟」入表**

- **性质**：判据边界 + 实现顺序问题；**疑似实现与已声明口径不一致（约定三）**。
- **实测证据（A 级）**：`[临时公告]天广实:中国国际金融股份有限公司关于北京天广实生物技术股份有限公司调整募集资金投资项目拟投入募集资金金额的核查意见` 以 `action=proposal`、`action_text=拟`、`subject=天广实` 入表。原因是 `build_event` 在 `proposal_candidate(title)` 为真时跳过 `procedural_disclosure` 检查（`if not proposal:`），随后 `detect_action` 命中前缀「公告」→ `publication`，再被 `proposal_disclosure.marker_pattern` 的「拟」覆盖为 `proposal`。中介机构核查意见按 §1.3 第 2 条与 §7.1.4 属观察项、不是事件。
- **影响**：第三方核查意见/中介文件因正文片段含「拟」被误当成公司拟议事件，污染事件表与主体归属（第三方中金公司意见被挂到天广实名下）。
- **解冻后要动哪一处**：优先按**已声明口径**修实现：`build_event` 中 `proposal` 分支不得豁免 §1.3 第 2 条明列的文种（核查意见/法律意见书/评估报告等），或在 `proposal_candidate` / `procedural_disclosure` 增加文种前置；同时复核 `proposal_disclosure.marker_pattern` 中「拟」的匹配边界（「拟投入金额」不是拟议动作）。若需改判据文字，按 R6 修订登记并判断是否计尝试次数。
- **翻案条件**：若作者解冻后裁决「第三方核查意见属于可观察披露事件」，则改判据正文并补样本；但在现行判据 §1.3 第 2 条未改前，现象按不一致登记。
- **现状**：仅登记；不改判据/规则集/引擎；不在错账新增条目（尚未实施修复，不构成「已确认的错」条目）。

**本次登记范围声明**：只追加本段；未改 `event_definition_zh.md`、未改 `rulesets/*.json`、未改 `timeline.py`、未改 `chains/*.yaml`、`chains/project_budget.json`、`*.record.runs.jsonl`、workflows、`desktop/`；未触发任何重算或重判；已冻结批次结论不受影响。

## 2026-12-28 规则集默认源移除不可达死源 `wallstreetcn`（`rulesets/zh.json` 指纹补记）

> 性质：只增不改——上方各段原文（含旧指纹）保留不动；本节追加在文末。口径：git blob 字节（LF）的 SHA-256，与「2026-12-27 指纹口径统一」段同一口径。

| 冻结对象 | 旧值（git blob LF 口径） | 新值（git blob LF 口径） |
|---|---|---|
| `phase0/timeline/rulesets/zh.json` | `207728D4CBC4835C5002DEC20AB5A34E90847086D1EED6C51ECD2C927BFE36D0` | `3BDFA4B58AAFC4D03B956EA8DF73B4C9802F66208A090FEF7E9C6BFD213875F7` |

- **变更原因**：`wallstreetcn`（域名 `api-one.wallstcn.com`）自 2026-11-28 起不可达，2026-12-28 实测 DNS 解析失败（NXDOMAIN，三次尝试同一错误），已按规矩在 `工具箱/registry.json` 标为 `retired`。本次仅从 `phase0/timeline/rulesets/zh.json` 的 `default_sources.topic` 与 `default_sources.entity` 移除 `wallstreetcn`，其它字段（`dedupe.merge_sources`、门槛、词表、版本号 `rules_v2-zh.8`）一律未动；不改任何判定线。
- **判定差异（A 级实跑）**：用改前（`HEAD:phase0/timeline/rulesets/zh.json`）与改后（工作区）两份规则集，按 `eval_external_sample.to_raw` + `timeline.build_event`、窗口 `2020-01-01`~`2026-12-31`，对既有 7 个中文语料共 668 条逐条复算并比较 `emitted` / `reason` / `action` / `subject` / `value_kind` 五项：**差异 0 条**（`changed=0, unchanged=668`，`emitted` 改前 141 / 改后 141）。分语料：`zh_samples` 80 条变 0、`zh_fresh_20261128` 128 条变 0、`zh_fresh_20261129` 92 条变 0、`zh_fresh_20261130` 10 条变 0、`zh_fresh_20261130_rolling` 136 条变 0、`zh_fresh_20261201` 127 条变 0、`zh_fresh_20261213` 95 条变 0。改动前后顶层仅 `default_sources` 一项不同。
- **旧指纹作废原因**：旧值 `207728d4…` 对应移除 `wallstreetcn` 之前的文件字节；默认源列表移除后 `rulesets/zh.json` 字节已变，旧值不能再用于核验现行规则集（旧值只作历史登记保留，不回改）。
- **尝试次数**：0 次。依据 AGENTS.md R6（计入尝试额度的是 `chains/*.yaml` 的 `judgement`、`chains/project_budget.json`、`*.record.runs.jsonl` 账本；本次均未动）与 `docs/判据修订登记.md` §1（改 `rulesets/*.json` 触发登记与差异表；只登记与复算、不调用 `run_chain` 时为 0 次）。本次不改判定口径，668 条判定差异 0，不消耗尝试额度。
- **登记**：`data/ruleset_regression_diff.json` 追加 `REV-2026-12-28-zh-default-sources-drop-wallstreetcn`；`python tests/run_ruleset_regression.py --verify-registry` 退出码 0。

## 2026-12-28 引擎指纹补记：源语言元数据与 `--list-sources`（`timeline.py`）

> 性质：只增不改——上方各段原文（含旧指纹）保留不动；本节追加在文末。口径：git blob 字节（LF）的 SHA-256，与「2026-12-27 指纹口径统一」段同一口径。

| 冻结对象 | 旧值（git blob LF 口径） | 新值（git blob LF 口径） |
|---|---|---|
| `phase0/timeline/timeline.py` | `F3FA50D62217FC80A033D9FA4063D978599B072BE1496828B7E732B3BFDDEDC7` | `CEA050F83900FE951AC81655DE4FDD351E911593F784968233B3D5B39BEA9A88` |

- **变更原因**：`1698b96`（`feat: add source lang metadata and --list-sources`）在 `phase0/timeline/timeline.py` 增补 `source_meta_registry` / `list_sources`、`load_source_registry` 的 `lang`/`status` 校验、`run` 的源语言与退役校验、`main` 的 `--list-sources` 与 `--start`/`--end` 必填校验及默认源过滤；只动取数层（源声明/插件加载）与入口层（CLI 参数与输出），未触及 `Ruleset`、`apply_filters`、`detect_action`、`extract_subject`、`compute_view`、`build_event` 等判定路径。规则集 `rulesets/zh.json`（`3BDFA4B5…`，`rules_v2-zh.8`）与判据正文 `event_definition_zh.md`（`9ED6FC81…`）均未改。
- **同类扫描（R1）**：自上一次显式登记引擎的修订（`4b1a572`，引擎 `0AC557A2…`）以来，改过 `timeline.py` 但未单独登记引擎哈希的提交还有：`eb44d1a`（`feat: add BSE disclosure fetcher to timeline`，新增 `fetch_bse` 并注册 `FETCHERS`，取数层）、`d77cccb`（`refactor: move timeline sources to declarative plugins`，适配器改为声明式插件加载，取数层）、`d082624`（`fix: validate timeline cli inputs and replay sources`，新增日期/语言/`--max-per-source` 校验与 `run`/`main` 入口调整，入口层）。三者的引擎字节已包含在旧引擎哈希 `F3FA50D6…` 中（`436fa87`/`f7c7747` 与 `d082624` 的 `timeline.py` 字节相同）；`1698b96` 之前的最后一次引擎登记 `33c63fc` 把 `before` 与 `after` 都写成 `F3FA50D6…`，未单列这三笔。
- **判定差异（A 级实跑）**：用改前引擎 `f7c7747:phase0/timeline/timeline.py`（`f3fa50d6…`）与改后引擎 `1698b96`/工作区（`cea050f8…`），规则集同为 `3bdfa4b5…`，按 `eval_external_sample.to_raw` + `timeline.build_event`、窗口 `2020-01-01`~`2026-12-31`，对既有 7 个中文语料共 668 条逐条复算并比较 `emitted` / `reason` / `action` / `subject` / `value_kind` 五项：**差异 0 条**（`changed=0, unchanged=668`，`emitted` 改前 141 / 改后 141）。分语料：`zh_samples` 80 条变 0、`zh_fresh_20261128` 128 条变 0、`zh_fresh_20261129` 92 条变 0、`zh_fresh_20261130` 10 条变 0、`zh_fresh_20261130_rolling` 136 条变 0、`zh_fresh_20261201` 127 条变 0、`zh_fresh_20261213` 95 条变 0。另以 `4b1a572` 引擎（`0ac557a2…`）对同一 668 条复算，同样差异 0 条（`emitted` 141 / 141）。
- **尝试次数**：0 次。依据 AGENTS.md R6（计入尝试额度的是 `chains/*.yaml` 的 `judgement`、`chains/project_budget.json`、`*.record.runs.jsonl` 账本；本次均未动）与 `docs/判据修订登记.md` §1（只登记与复算、不调用 `run_chain` 时为 0 次）。本次不改判定口径，668 条判定差异 0，不消耗尝试额度。
- **登记**：`data/ruleset_regression_diff.json` 追加 `REV-2026-12-28-zh-engine-source-lang-metadata`；`python tests/run_ruleset_regression.py --verify-registry` 退出码 0。

