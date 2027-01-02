# 契约 · 面板插件（v1）

> 创建日：2026-12-30 ｜ 依据代际：C3 清单外插件品类补齐（面板继续走布局自由字符串，不设品类白名单）；T7 补协议版本与启停默认值 ｜ 最后实质修订：2027-01-02
> 适用范围：`plugins/*.json` 中 `kind=panel` 的声明、`desktop/ui/src/layout/pluginPanels.ts` 的通用加载/渲染、`desktop/ui/src/layout/LayoutCanvas.tsx` 的合并入口、`tests/check_plugin_contracts.py` 的静态校验。
> 目的：新增一个面板块 = 新增一份声明 JSON，`desktop/ui/src/App.tsx` 一行不动；面板只声明内容，不携带判定线与门槛。

## 0. 权威边界（谁 owner 什么）

| 内容 | 唯一 owner |
|---|---|
| 布局文档形状（`panel` 为自由字符串） | `schemas/layout.schema.json` 与 `docs/面板拼装口径.md`（后者在 `docs/`、不入库） |
| 面板插件声明的形状、必填键、内容类型 | 本文件 |
| 声明与实现的静态校验 | `tests/check_plugin_contracts.py`（本文件是它的判据文本） |
| 前端通用加载与渲染 | `desktop/ui/src/layout/pluginPanels.ts` |
| 页面内建面板登记表 | `desktop/ui/src/pages/Home.tsx`、`desktop/ui/src/pages/Judgments.tsx`（本契约不改它们） |
| 前端入口 | `desktop/ui/src/App.tsx`（本契约不改它） |

面板插件的 `id` 进入布局块的 `panel` 字段；布局 `panel` 仍为自由字符串，`schemas/layout.schema.json` 不设白名单、不改 schema（与 `docs/面板拼装口径.md` 第 9 节 C3-4 约束一致）。

## 1. 声明文件：必填字段与语义

声明是一个 UTF-8 JSON 对象，放在 `plugins/<id>.json`；`id` 必须等于文件名 stem，且满足 `^[a-z0-9][a-z0-9_-]*$`。顶层只允许下列键：

| 字段 | 类型 | 必填 | 语义 |
|---|---|---|---|
| `protocol` | string | 是 | 固定为 `"mnx-plugin/1"`；缺失或不支持由宿主拒绝 `PLUGIN_PROTOCOL_UNSUPPORTED`，前端加载器跳过该声明。 |
| `default_enabled` | bool | 是 | 启停表 `plugin-state.json` 未记录该项时的默认启用值；前端加载器对 `false` 不进入「加块」列表。 |
| `schema_version` | int | 是 | 当前为 `1`。 |
| `kind` | string | 是 | 固定为 `"panel"`。 |
| `id` | string | 是 | 面板标识；等于文件名 stem；也是布局块 `panel` 的取值。 |
| `name` | string | 是 | 面板显示名（面板自带文案，不是壳的界面文案 owner）。 |
| `description` | string | 否 | 说明文字，不显示为判据。 |
| `surface` | string | 是 | 允许显示的工作面：`"home"` / `"judgments"` / `"any"`。 |
| `min_w` / `min_h` | int | 是 | 最小占格，正整数 `≥ 1`；校验器检查不越 `grid.columns` 上限 24（宽度）且 `min_w ≤ default_w`、`min_h ≤ default_h`。 |
| `default_w` / `default_h` | int | 是 | 加块时的默认占格，正整数 `≥ 1`；`default_w ≤ 24`。 |
| `content` | object | 是 | 声明式内容，只允许下列三种 `type`： |

`content` 的三种合法形状：

| `content.type` | 必填键 | 语义 |
|---|---|---|
| `"list"` | `items`: 非空数组，每项 `{ "label": string, "value": string }` | 渲染为条目列表。 |
| `"kv"` | `items`: 非空数组，每项 `{ "key": string, "value": string }` | 渲染为键值行。 |
| `"text"` | `text`: 非空字符串 | 渲染为一段文本。 |

三种形状均可带选填 `title: string`。`content.items[]` 只允许 `label` / `value` 或 `key` / `value`，不得嵌套判据字段。

## 2. 明确禁止的内容（校验器拒绝）

面板是展示单元，不是判据或权限 owner（`docs/面板拼装口径.md` 第 1、8 节）：

- 禁止出现 `judgement`、`thresholds`、`pass_corr`、`noise_band`、`ruleset`、`gate`、`gate_rule` 等判定线 / 门槛键（顶层或 `content` 内出现即拒绝）；
- 禁止写像素尺寸（`px`、`width_px` 等）；尺寸只写格子；
- 禁止在声明里写任何取数请求、脚本路径、命令或网络地址（面板不取数、不执行代码）；
- 禁止改 `schemas/layout.schema.json` 来给面板登记白名单。

## 3. 运行时语义（前端通用加载）

- `desktop/ui/src/layout/pluginPanels.ts` 在构建期用 Vite `import.meta.glob` 收集 `plugins/*.json`，只取 `kind=panel` 且形状合法的声明，按 `surface`（或 `any`）生成 `PanelSpec`，合并进 `LayoutCanvas` 的 `panels` 表。
- 同名冲突时页面内建面板优先（避免插件覆盖壳的红线块）；未知或损坏声明被跳过，未知 `panel` 按既有 `unknown-panel` 问题报出，不静默丢块。
- 渲染函数只把 Declarative `content` 画成 DOM（列表 / 键值 / 文本），不发起 fetch、不读取判定线、不含语言分支。
- 新增面板步骤：把 `plugins/<id>.json` 放进目录 → 运行 `python tests/check_plugin_contracts.py` → `npm run build`（在 `desktop/ui`）→ 界面编辑态「加块」列表出现该面板，加入后布局块 `panel` 写为该 `id` 并渲染 `content`。`desktop/ui/src/App.tsx` 不改。
- 宿主门禁 `plugin_host.gate_panel()` 只读声明 JSON，校验 `protocol`、`default_enabled`、必填字段、禁带判定线键与启停表状态（不导入任何代码）；面板失败只记入该插件的失败/拒绝记录，不得影响数据链与判定产出。启停表路径解析与拒绝码见 `contracts/plugin_judge_factor.md` §3.1（唯一 owner 是 `phase0/timeline/plugin_state.py`）。

## 4. 正反例与校验命令

| 角色 | 路径 | 结果 |
|---|---|---|
| 正例 | `plugins/example_panel.json` | `python tests/check_plugin_contracts.py` 输出 `[OK] plugins/example_panel.json ...`，退出码 0 |
| 反例 | `tests/fixtures/plugin_contract_samples/bad_panel.json` | 含 `judgement` 键且尺寸非法；校验器报 `[FAIL] ... :: $.judgement :: ...`，退出码 1 |

```
python tests/check_plugin_contracts.py
python tests/check_plugin_contracts.py --plugin plugins/example_panel.json
```

静态校验只证明「声明符合契约」；「界面真的出现新块」由构建与界面实跑单独证明，两者不互相顶替。

## 5. 本轮实现关系

- 新增：`contracts/plugin_panel.md`、`plugins/example_panel.json`、`desktop/ui/src/layout/pluginPanels.ts`、`tests/check_plugin_contracts.py` 中的面板校验、`tests/fixtures/plugin_contract_samples/bad_panel.json`。
- 改动：`desktop/ui/src/layout/LayoutCanvas.tsx` 只把 `panels` 换成合并了插件面板的只读映射（通用接线一次）；`desktop/ui/vite.config.ts` 未改，`import.meta.glob('../../../../plugins/*.json')` 已能跨目录收集且构建通过。
- 演示命令（构建期打包 + 界面实跑）：`npm run build`；`npx vite preview --host 127.0.0.1 --port 4173` 后用无头浏览器点「布局」→「加块」选「示例插件面板」→ 块标题与正文（`plugins/example_panel.json`）出现。CI 的 `desktop-ui-build` job 只做 `npx tsc --noEmit && npm run build` 机器校验。
- 未改：`desktop/ui/src/App.tsx`、`schemas/layout.schema.json`、页面内建面板登记表、工作流文件。
