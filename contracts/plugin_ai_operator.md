# 契约 · AI 操作员插件（v1）

> 创建日：2026-12-30 ｜ 依据代际：C3 清单外插件品类补齐（AI 操作员只做只读任务，结果回内核）；T7 补协议版本、启停表与失败隔离 ｜ 最后实质修订：2027-01-02
> 适用范围：`plugins/*.json` 中 `kind=ai_operator` 的声明、`omninexus/ai_operator.py` 的通用加载与执行器、`tests/check_plugin_contracts.py` 的静态校验。
> 目的：换一个 AI 操作员只换一份声明（或换一个符合本契约的适配器命令），`omninexus/ai_operator.py` 一行不动；只读权限、输入、输出与失败处理都由契约机器检查。

## 0. 权威边界（谁 owner 什么）

| 内容 | 唯一 owner |
|---|---|
| 操作员声明的形状、权限、输入/输出、失败策略 | 本文件 |
| 声明与适配器实现的静态校验 | `tests/check_plugin_contracts.py`（本文件是它的判据文本） |
| 通用加载、权限拒绝、超时与输出校验 | `omninexus/ai_operator.py` |
| 适配器实现 | 声明 `command` 指向的脚本/命令（本仓库示例在 `plugins/operators/`） |
| 执行证据与替换对比 | `tests/test_ai_operator.py` |

操作员**不进入判定层**：它只做只读任务并把结构化结果交回调用方；判定仍归规则集与引擎（与 `phase0/timeline/backlog_ai_assist.md` 的硬约束一致）。

## 1. 声明文件：必填字段与语义

声明是一个 UTF-8 JSON 对象，放在 `plugins/<id>.json`；`id` 必须等于文件名 stem，且满足 `^[a-z0-9][a-z0-9_-]*$`。顶层只允许下列键：

| 字段 | 类型 | 必填 | 语义 |
|---|---|---|---|
| `protocol` | string | 是 | 固定为 `"mnx-plugin/1"`；缺失或不支持返回 `PLUGIN_PROTOCOL_UNSUPPORTED`。 |
| `default_enabled` | bool | 是 | 启停表 `plugin-state.json` 未记录该项时的默认启用值。 |
| `schema_version` | int | 是 | 当前为 `1`。 |
| `kind` | string | 是 | 固定为 `"ai_operator"`。 |
| `id` | string | 是 | 唯一标识，等于文件名 stem。 |
| `name` | string | 是 | 人类可读名称。 |
| `description` | string | 否 | 说明文字。 |
| `transport` | string | 是 | v1 只允许 `"stdio_command"`：任务 JSON 写适配器 stdin，结果 JSON 从 stdout 读。 |
| `command` | string[] | 是 | 非空 argv 数组，不经过 shell；允许占位符 `{python}`（当前解释器）与 `{repo}`（仓库根）；不允许绝对路径（保证换机可用）。 |
| `permissions` | object | 是 | 见 §2。 |
| `timeout_s` | number | 是 | 单次任务超时秒数，正数且 `≤ 300`。 |
| `input_contract` | object | 是 | `{ "required": string[] }`，必须含 `task_id` / `op` / `path` / `read_only`，可另含 `params`。 |
| `output_contract` | object | 是 | `{ "success_required": string[], "error_required": string[] }`；前者必须含 `ok` 与 `result`，后者必须含 `ok` / `error_code` / `message`。 |
| `failure_policy` | object | 是 | 四键 `timeout` / `nonzero_exit` / `invalid_json` / `permission_violation`；v1 取值只允许 `timeout` 与 `nonzero_exit` 为 `"fail_closed"`，`invalid_json` 与 `permission_violation` 为 `"reject"`。 |

### 1.1 权限（`permissions`）

| 键 | 类型 | 合格线 |
|---|---|---|
| `read_only` | bool | 必须为 `true`；v1 不接受任何写权限操作员。 |
| `write` | bool | 必须为 `false`。 |
| `network` | bool | 必须为 `false`。 |
| `paths` | string[] | 非空仓库相对路径数组，每条路径必须存在且不含 `..`；是操作员可读取的白名单。 |

校验器还静态扫描 `command` 中的 `.py` 适配器文件：禁止写文件 / 网络 / 子进程类导入与调用（`requests` / `urllib` / `socket` / `http` / `subprocess` / `shutil`、`open` 写模式、`write_text` / `write_bytes` / `unlink` / `remove` / `system` 等）。运行时先校验权限，再启动适配器；适配器必须遵守只读声明。

## 2. 输入契约（stdin JSON）

调用方交给 `omninexus/ai_operator.py` 的任务对象：

| 字段 | 类型 | 必填 | 语义 |
|---|---|---|---|
| `task_id` | string | 是 | 任务标识，原样回显到结果外层。 |
| `op` | string | 是 | 只读操作名；v1 示例为 `file_stats`（输出文件字节数、行数、SHA256）。 |
| `path` | string | 是 | 仓库相对路径，必须落在声明 `permissions.paths` 白名单内。 |
| `read_only` | bool | 是 | 必须为 `true`；缺失或为 `false` 一律拒绝（`OP_PERMISSION_DENIED`）。 |
| `params` | object | 否 | 操作参数；只读任务允许为空对象。 |

任务中若出现 `write: true`、`network: true` 或白名单外路径，`omninexus/ai_operator.py` 在启动适配器前直接拒绝，不把请求交给操作员。

## 3. 输出契约（stdout JSON）

适配器必须输出**一个** JSON 对象：

- 成功：`{"ok": true, "result": { ... }}`；结果字段由 `op` 规定。
- 失败：`{"ok": false, "error_code": "OP_...", "message": "..."}`。

执行器校验输出形状后返回给调用方：成功为 `{"ok": true, "operator_id": <id>, "task_id": <task_id>, "result": {...}}`，失败为 `{"ok": false, "operator_id": <id>, "task_id": <task_id>, "error_code": "...", "message": "..."}`。任何未通过形状校验的输出都按 `OP_BAD_OUTPUT` fail closed，不得把原始文本当结果返回。

**T7 门禁与启停**：`gate_operator()` 只读声明 JSON 与引用文件（`command` 指向的文件存在、权限路径存在），门禁阶段不导入任何代码；启停表 `plugin-state.json` 与协议/超时默认值口径见 `contracts/plugin_judge_factor.md` §3.1（唯一 owner 是 `phase0/timeline/plugin_state.py`）。操作员单次超时以声明 `timeout_s` 为准（必填，≤ 300 秒）。

## 4. 失败处理（机器判据）

| 错误码 | 触发 | 行为 |
|---|---|---|
| `PLUGIN_PROTOCOL_UNSUPPORTED` | 声明缺失 `protocol` 或协议不在受支持列表 | 不导入代码、不启动适配器，返回失败对象 |
| `PLUGIN_DISABLED` | 启停表 `plugin-state.json` 中该项 `enabled: false` | 不导入代码、不启动适配器，返回失败对象 |
| `PLUGIN_RUNTIME_ERROR` | 执行期未预期异常 | 返回失败对象，由宿主记拒绝记录并继续其它插件 |
| `OP_LOAD` | 声明缺失 / JSON 损坏 / 必需键缺失 / 权限或失败策略非法 / `command` 引用的文件不存在 | 不启动适配器，返回失败对象 |
| `OP_PERMISSION_DENIED` | 任务未标 `read_only: true`、请求写/网络、路径不在白名单或含 `..`、绝对路径 | 不启动适配器，直接拒绝 |
| `OP_TIMEOUT` | 适配器超过 `timeout_s` | 终止子进程，返回 `failure_policy.timeout`（fail_closed） |
| `OP_NONZERO_EXIT` | 适配器退出码非 0 | 返回 `failure_policy.nonzero_exit`（fail_closed），`message` 带 stderr 截断 |
| `OP_INVALID_JSON` | stdout 不是合法 JSON 对象 | 返回 `failure_policy.invalid_json`（reject） |
| `OP_BAD_OUTPUT` | 缺 `ok` / 成功缺 `result` / 失败缺 `error_code` 或 `message` / 类型不对 | 拒绝，不返回部分结果 |
| `OP_EXEC_ERROR` | 命令无法启动（解释器缺失、权限等） | 返回失败对象，不静默回退到其它操作员 |

- 所有失败路径都写 `error_code` 与 `message`，禁止静默吞异常或把异常文本当成功结果。
- 操作员不可用时由调用方决定是否换一个声明重试；执行器本身不做自动切换（换操作员属于调用方或配置层，不改内核）。
- 不做自动重试、不做并发、不解析自然语言、不调外部网络；这些属范围否定，不在 v1。

## 5. 替换演练

| 角色 | 路径 | 说明 |
|---|---|---|
| 操作员 A | `plugins/example_operator_a.json` + `plugins/operators/operator_a.py` | 逐块读取 + `hashlib` 计算 `file_stats` |
| 操作员 B | `plugins/example_operator_b.json` + `plugins/operators/operator_b.py` | 流式分块读取 + 独立计数实现同一个 `file_stats` |

同一任务（`task_id` / `op` / `path` / `read_only: true`）分别交给 A、B：只换 `--operator` 的声明路径，`omninexus/ai_operator.py` 一行不动，两者返回的 `result.bytes` / `result.lines` / `result.sha256` 逐字段一致。

```
python -m omninexus.ai_operator --operator plugins/example_operator_a.json --task '{"task_id":"t1","op":"file_stats","path":"data/align_check.csv","read_only":true}'
python -m omninexus.ai_operator --operator plugins/example_operator_b.json --task '{"task_id":"t1","op":"file_stats","path":"data/align_check.csv","read_only":true}'
python -m unittest tests.test_ai_operator
```

## 6. 正反例与校验

| 角色 | 路径 | 结果 |
|---|---|---|
| 正例 | `plugins/example_operator_a.json`、`plugins/example_operator_b.json` | `python tests/check_plugin_contracts.py` 输出 `[OK] ...`，退出码 0 |
| 反例 | `tests/fixtures/plugin_contract_samples/bad_operator.json` | 含 `write: true`、`network: true` 与绝对路径命令；校验器报 `[FAIL] ... :: $.permissions.write :: ...`，退出码 1 |

```
python tests/check_plugin_contracts.py
python tests/check_plugin_contracts.py --plugin plugins/example_operator_a.json
```

## 7. 本轮实现关系

- 新增：`contracts/plugin_ai_operator.md`、`plugins/example_operator_a.json`、`plugins/example_operator_b.json`、`plugins/operators/operator_a.py`、`plugins/operators/operator_b.py`、`omninexus/ai_operator.py`、`tests/test_ai_operator.py`、`tests/fixtures/plugin_contract_samples/bad_operator.json`。
- 未改：`phase0/timeline/timeline.py`、`omninexus/core.py`、`chains/*.yaml`、规则集、账本与工作流文件。
- 边界：v1 只演练本机只读参考操作员（A/B），不调用真实外部 AI CLI；真实 TRAE / Codex 接入只需新增一份同契约声明（若其适配器需网络则不在 v1 只读范围内，须先走契约修订）。
