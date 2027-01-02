# 契约 · 判据与因子插件（v1）

> 创建日：2026-12-30 ｜ 依据代际：C3 清单外插件品类补齐（与 R24 判据与引擎解耦同一条尺子）；T7 补协议版本化、外置启停表与宿主失败隔离 ｜ 最后实质修订：2027-01-02
> 适用范围：`plugins/*.json` 中 `kind=judge` 与 `kind=factor` 的声明、`phase0/timeline/plugin_host.py` 的通用宿主、`tests/check_plugin_contracts.py` 的静态校验。
> 目的：新增一个判据插件或因子插件 = 新增声明文件（因子另加实现文件），引擎 `phase0/timeline/timeline.py` 与 `omninexus/core.py` 一行不动；判据始终是规则集数据，不进入共用层代码。

## 0. 权威边界（谁 owner 什么）

| 内容 | 唯一 owner |
|---|---|
| 事件判据（动作动词表、门槛、拒绝码、正反例样本） | `phase0/timeline/rulesets/<lang>.json` |
| 现有规则集的契约校验 | `tests/check_ruleset_contract.py`（规则集契约校验器；判据文本见 `phase0/timeline/event_definition_zh.md`、`phase0/timeline/event_definition.md`） |
| 判据/因子插件声明形状、必填键、失败语义 | 本文件 |
| 声明与实现的静态校验 | `tests/check_plugin_contracts.py`（本文件是它的判据文本） |
| 通用加载、调度、IO、输出格式 | `phase0/timeline/plugin_host.py`（只承载与判据无关的共用职责） |
| 内核判定入口 | `phase0/timeline/timeline.py` 的 `build_event`（本契约不改它） |
| 执行证据与回归 | `tests/test_c3_plugins.py` |

冲突时：判据以规则集文件为准，事件字段以 `phase0/timeline/schema.md` 为准；本契约不复制任何一条判据数值、词表或正则。

## 1. R24 硬约束（写进机器校验）

1. **引擎与宿主不得出现以语言为条件的分支**：`phase0/timeline/plugin_host.py` 与因子实现文件中不得出现 `if lang`、`lang ==`、按 `zh`/`en` 取不同词表或门槛的写法；语言差异只落在 `rulesets/<lang>.json`。
2. **加一门语言 = 新增一份规则集文件，宿主与引擎一行不动**：判据插件声明只引用规则集路径，不在声明里复制语言标识（声明里出现 `lang` 键即拒绝，避免两个语言值打架）。
3. **规则集至少承载四样东西**：动作动词表（`actions` + `action_patterns`）、门槛（`gates`）、拒绝码（`reject_codes`）、正反例样本（`samples.positive` 与 `samples.negative`，每条带 `text` / `ref` / `expect`）。缺任一项，引用它的判据插件不得通过校验。
4. **共用层只放与判据无关的东西**：`plugin_host.py` 只做加载声明、解析规则集、调用引擎入口、调度因子函数与输出 JSON；判据本身来自规则集，且每条判定必须能指出它读的是规则集里的哪一项（见 §2 `decisions[].reads`）。

## 2. 判据插件声明（`kind: "judge"`）

声明是一个 UTF-8 JSON 对象，放在 `plugins/<id>.json`；`id` 必须等于文件名 stem。顶层只允许下列键（出现多余键即校验失败，尤其禁止复制 `lang` / `actions` / `action_patterns` / `gates` / `reject_codes` / `samples` / `filters` 等规则集内容）：

| 字段 | 类型 | 必填 | 语义 |
|---|---|---|---|
| `protocol` | string | 是 | 固定为 `"mnx-plugin/1"`；底座只认受支持协议列表，缺失或不支持一律拒绝 `PLUGIN_PROTOCOL_UNSUPPORTED`，不设旧版兼容分支。 |
| `default_enabled` | bool | 是 | 启停表 `plugin-state.json` 未记录该项时的默认启用值。 |
| `schema_version` | int | 是 | 声明格式版本，当前为 `1`。 |
| `kind` | string | 是 | 固定为 `"judge"`。 |
| `id` | string | 是 | 唯一标识，必须等于文件名 stem。 |
| `name` | string | 是 | 人类可读名称。 |
| `description` | string | 否 | 说明文字，不作判据。 |
| `ruleset` | string | 是 | 仓库相对路径，指向一份已存在的规则集 JSON。 |
| `entry` | string | 是 | 引擎判定入口，格式 `<仓库相对路径>:<函数名>`，例如 `phase0/timeline/timeline.py:build_event`；校验器确认文件存在且函数已定义。 |
| `decisions` | array | 是 | 非空数组；每条 `{ "id": string, "reads": string[] }`。`id` 在本声明内唯一；`reads` 每项是规则集内的字段路径，必须能解析到非空值（数组用 `[]` 表示逐项，如 `filters[].key`）。 |

**判定来源的可核口径**：`decisions[].reads` 把「某条判定」直接绑到「哪份规则集的哪一项」。校验器逐条解析路径；接受验收时可直接指认，例如：

```json
{
  "kind": "judge",
  "id": "example_judge",
  "ruleset": "phase0/timeline/rulesets/zh.json",
  "entry": "phase0/timeline/timeline.py:build_event",
  "decisions": [
    {"id": "action_detect", "reads": ["actions", "action_patterns"]},
    {"id": "filter_reject", "reads": ["filters[].key", "filters[].pattern", "reject_codes"]},
    {"id": "thresholds", "reads": ["gates.excerpt_min", "gates.subject_min_len", "gates.subject_max_len"]},
    {"id": "sample_verification", "reads": ["samples.positive", "samples.negative"]}
  ]
}
```

节选自 `plugins/example_judge.json`。由此可核：动作判定读 `phase0/timeline/rulesets/zh.json` 的 `actions` 与 `action_patterns`；过滤拒绝读同文件的 `filters[].key` / `filters[].pattern` 与 `reject_codes`；门槛读 `gates.*`；样本核验读 `samples.*`。

**运行语义**：`phase0/timeline/plugin_host.py` 的 `judge_provenance(plugin_path)` 解析每条 `decisions[].reads` 并返回对应规则集路径与项；`evaluate_judge(plugin_path, item, start, end)` 读取声明所引用的规则集，构造 `timeline.Ruleset`，再以声明 `entry` 绑定的 `timeline.build_event(item, start, end, ruleset=rs)` 执行并返回事件、原因与来源映射。门禁/加载阶段（`gate_plugin`、`load_judge_ruleset`）声明损坏、规则集缺失、字段路径解析不到时抛 `PluginContractError`（带拒绝码），不设静默默认值；执行入口 `evaluate_judge` 捕获这些失败与超时，返回 `(None, "<错误码>: <摘要>", provenance含 error_code)`，由 `PluginRun` 记入拒绝记录并继续其它插件。

## 3. 因子插件声明（`kind: "factor"`）与实现

因子插件由声明 `plugins/<id>.json` 与实现 `plugins/<id>.py` 组成（实现路径以声明为准）。声明顶层只允许下列键（出现 `lang` 即拒绝：因子是数值计算，不按语言分支）：

| 字段 | 类型 | 必填 | 语义 |
|---|---|---|---|
| `protocol` | string | 是 | 固定为 `"mnx-plugin/1"`；缺失或不支持拒绝 `PLUGIN_PROTOCOL_UNSUPPORTED`。 |
| `default_enabled` | bool | 是 | 启停表未记录该项时的默认启用值。 |
| `schema_version` | int | 是 | 当前为 `1`。 |
| `kind` | string | 是 | 固定为 `"factor"`。 |
| `id` | string | 是 | 唯一标识，等于文件名 stem。 |
| `name` | string | 是 | 人类可读名称。 |
| `description` | string | 否 | 说明文字。 |
| `implementation` | string | 是 | 仓库相对 `.py` 路径，必须存在。 |
| `function` | string | 是 | 实现文件中的顶层函数名，签名 `compute(inputs: dict, params: dict) -> dict`（`params` 可省略默认值）。 |
| `inputs` | array | 是 | 非空数组；每项 `{ "name": string, "type": string, "required": bool(可选) }`；`type` 属于 `number[]` / `number` / `string` / `boolean`。 |
| `params` | array | 否 | 每项 `{ "name": string, "type": string, "default": 任意, "min"?: 数字, "max"?: 数字 }`；类型同 inputs。 |
| `outputs` | array | 是 | 非空数组；每项 `{ "name": string, "type": string }`；`compute` 返回的字典键集合必须恰为这些 `name`。 |
| `examples` | array | 是 | 非空数组；每项 `{ "id": string, "input": { "inputs": object, "params": object }, "expect": object }`；`expect` 的键必须与 `outputs` 一致，`input.inputs` 的键必须在 `inputs` 内，`input.params` 的键必须在 `params` 内。 |

**实现约束**（共用层与纯函数边界）：

- 实现文件只允许纯计算导入（`math` / `statistics` / `decimal` / `fractions` / `typing` / `__future__` / `numpy` / `pandas`）；禁止 `requests` / `urllib` / `socket` / `http` / `subprocess` / `shutil` / `random` / `time` / `datetime` 等 I/O、网络、非确定性来源。
- 禁止写入文件与网络调用（校验器 AST 检查 `open` 写模式、`write_text`、`write_bytes`、`unlink`、`remove`、`system` 等）。
- 不写死语言分支；数值公式的全部参数在声明 `params` 中给出默认值，不在代码里另存第二份。
- 失败时抛 `ValueError` 并写明原因；宿主捕获后返回 `{"ok": false, "error_code": "FACTOR_ERROR", "message": ...}`，不编造输出。

**运行语义**：`plugin_host.run_factor(plugin_path, inputs, params=None)` 按声明校验输入与输出键，合并 `params` 默认值后调用实现函数，成功返回 `{"ok": true, "factor_id": <id>, "result": {...}}`；声明或用例形状不符返回 `PLUGIN_CONTRACT_INVALID`，计算失败返回 `FACTOR_ERROR`，超时返回 `PLUGIN_TIMEOUT`，其它执行异常返回 `PLUGIN_RUNTIME_ERROR`。`run_factor_examples(plugin_path)` 逐条跑声明里的 `examples` 并比对 `expect`。

## 3.1 协议、启停表与失败隔离（T7）

- **协议**：四类插件声明统一顶层 `protocol`，共用模块 `phase0/timeline/plugin_state.py` 的 `SUPPORTED_PROTOCOLS` 是唯一列表（当前仅 `mnx-plugin/1`）；缺失或不支持返回 `PLUGIN_PROTOCOL_UNSUPPORTED`，不加载该插件，其余插件继续。
- **启停表**：独立文件 `plugin-state.json`，结构 `{"protocol":"mnx-plugin/1","plugins":{"<plugin_id>":{"enabled":false}}}`；只记录用户改过的项，未记录时读声明的 `default_enabled`；绝不写回插件声明。开发态落 `phase0/timeline/out/plugin-state.json`，安装态落 `%APPDATA%\com.omninexus.desktop\workspace\plugin-state.json`，路径解析统一走 `plugin_state.plugin_state_path()`。被禁用的插件返回 `PLUGIN_DISABLED`，不导入代码、不执行。
- **加载前门禁**：`plugin_host.gate_plugin()` 只读声明 JSON，校验 `protocol`、必填字段、引用的规则集/实现/入口文件是否存在及 `decisions[].reads` 是否可解析；门禁阶段只做 AST 解析，不导入任何代码。
- **执行隔离**：判据/因子调用包统一默认超时 `DEFAULT_CALL_TIMEOUT_S = 5.0` 秒（`plugin_state.DEFAULT_CALL_TIMEOUT_S`，可显式传入 `timeout_s` 覆盖）与异常捕获；失败只把该插件标记 `failed` 并记一条含 `plugin_id` / `kind` / `error_code` / `message` 的拒绝记录，其它插件继续；`PluginRun` 在同一次运行内对已 `failed` 的插件不再重试。
- **拒绝码**：`PLUGIN_PROTOCOL_UNSUPPORTED`、`PLUGIN_CONTRACT_INVALID`、`PLUGIN_DISABLED`、`PLUGIN_TIMEOUT`、`PLUGIN_RUNTIME_ERROR`。
- **面板隔离**：面板声明失败只进入面板失败记录，不影响数据链与判定产出。

## 4. 正反例与校验命令

| 角色 | 路径 | 结果 |
|---|---|---|
| 正例（判据） | `plugins/example_judge.json` | `python tests/check_plugin_contracts.py` → `[OK]`，退出码 0；`python phase0/timeline/plugin_host.py judge plugins/example_judge.json` 解析出每条判定绑定的规则集项；`python -m unittest tests.test_c3_plugins` 用该插件入口跑通规则集正反例样本 |
| 正例（因子） | `plugins/example_factor.json` + `plugins/example_factor.py` | 校验通过；`python -m unittest tests.test_c3_plugins` 跑通声明内全部 `examples` |
| 反例（判据） | `tests/fixtures/plugin_contract_samples/bad_judge.json` | 声明带 `lang` 且 `reads` 指向不存在项，校验器报 `[FAIL] ... :: $.decisions... :: ...`，退出码 1 |
| 反例（因子） | `tests/fixtures/plugin_contract_samples/bad_factor.json` | 缺 `implementation` / `outputs` 类型错，校验器退出码 1 |

校验入口（纯标准库、仓库相对路径、换机可用）：

```
python tests/check_plugin_contracts.py
python tests/check_plugin_contracts.py --plugin plugins/example_judge.json
python -m unittest tests.test_c3_plugins
```

校验器退出码：0 全部通过；1 契约违反；2 文件读取或 JSON 解析失败。报错格式 `[FAIL] <文件> :: <JSON 路径> :: <原因与后果>`，不产出人工核对清单。

## 5. 本轮实现关系

- 新增：`contracts/plugin_judge_factor.md`、`plugins/example_judge.json`、`plugins/example_factor.json`、`plugins/example_factor.py`、`phase0/timeline/plugin_host.py`、`tests/check_plugin_contracts.py`、`tests/test_c3_plugins.py`、`tests/fixtures/plugin_contract_samples/`。
- 未改：`phase0/timeline/timeline.py`、`omninexus/core.py`、`phase0/timeline/rulesets/*.json`、`chains/*.yaml`、账本与冻结批次。
- R24 落点：`plugin_host.py` 只做加载/调度/输出，判据读哪份规则集哪一项由 `decisions[].reads` 声明并由校验器逐条解析；规则集四件套由本校验器与 `tests/check_ruleset_contract.py` 双重检查。
