# 契约 · 数据源插件（取数层，v1）

> 创建日：2026-12-28 ｜ 依据代际：取数层插件化（R24 判据与引擎解耦的同一条尺子）；T7 补协议版本、外置启停表与加载前门禁 ｜ 最后实质修订：2027-01-02
> 适用范围：`phase0/timeline/sources/*.json` 与 `phase0/timeline/timeline.py` 的通用取数加载器。
> 目的：新增一个数据源 = 新增一份声明 JSON，引擎 `phase0/timeline/timeline.py` 一行不动；单个源声明损坏或抓取失败不得拖垮其它源。

**权威边界（谁 owner 什么）**

| 内容 | 唯一 owner |
|---|---|
| 取数层 raw item 与判定层的边界、事件字段 | [contract_fetch_to_judge.md](contract_fetch_to_judge.md)、[schema.md](schema.md) |
| 每个源的声明（endpoint/字段映射/时间口径/url_kind/dedupe_key） | `phase0/timeline/sources/<id>.json`（本契约只规定形状与必填项） |
| `url_kind` 到 `data_quality` 的映射 | `rulesets/*.json` 的 `data_quality.by_url_kind` |
| 声明与输出字段的静态校验 | `tests/check_source_contract.py`（本契约是它的判据文本） |
| 取数输出回归基准与链重放输入（唯一份） | `tests/fixtures/sources/<id>/snapshot.json`（必须带真实 `fetched_at_utc`，占位符使快照不可重放）+ `tests/replay_sources.py` |

本契约不复制 `schema.md` 的事件字段表；两者冲突时以 `schema.md` 为准。

## 1. 声明文件：必填字段与语义

每份声明是一个 UTF-8 JSON 对象，放在 `phase0/timeline/sources/<id>.json`。引擎按目录加载，按文件名 stem 作为注册键 `id`。

**必填字段**（缺任一，`load_source_registry()` 把该源隔离为加载失败，不影响其它源；加载前门禁只读声明 JSON 与引用字段，不导入任何代码；启停表路径解析与拒绝码口径见 `contracts/plugin_judge_factor.md` §3.1）：

| 字段 | 类型 | 语义 |
|---|---|---|
| `protocol` | string | 固定为 `"mnx-plugin/1"`；缺失或不支持时拒绝码 `PLUGIN_PROTOCOL_UNSUPPORTED`，该源不加载，其它源继续。 |
| `default_enabled` | bool | 启停表 `plugin-state.json` 未记录该项时的默认启用值；`enabled: false` 的源不注册取数能力、不出现在 `--list-sources`。 |
| `id` | string | 源唯一标识，必须等于文件名 stem；也是 `FETCHERS` 的注册键与默认 `source_id`。 |
| `name` | string | 人类可读名称（诊断/清单用）。 |
| `lang` | string | 源内容语言，只允许 `zh` 或 `en`；判据语言必须与所选源组语言一致，一次运行只允许同一语言的源。源清单的唯一 owner 是声明文件，桌面壳通过 `timeline.py --list-sources` 读取，不另存名单。 |
| `status` | string | 源状态，只允许 `active` 或 `retired`（缺省按 `active`）；`retired` 源不出现在 `--list-sources` 的可选清单中，引擎拒绝运行该源。 |
| `endpoint` | string | 请求 URL 模板；支持占位符 `{query}`、`{query_plus}`、`{start}`、`{end}`、`{limit}`、`{page}`、`{page_size}`、`{cfg.<key>}` 以及本声明 `vars` 里的名字。`{cfg.<key>}` 缺失时抛 `RulesetConfigError`，引擎不设语言/地区默认值。 |
| `method` | string | 只允许 `"GET"` 或 `"POST"`。 |
| `fields` | object | 输出字段映射：键是输出字段名，值是值规格（见 §1.2）。输出字段契约见 §2。 |
| `time` | object | 时间字段与时区归一规则（见 §1.3）。 |
| `url_kind` | string | 载体类型，必须落在规则集 `data_quality.by_url_kind` 的键中（当前 `zh.json` 为 `official` / `publisher` / `aggregator`）；`fields.url_kind` 必须写 `{"var": "url_kind"}`，不得另写一份字面量（R3 单源）。 |
| `dedupe_key` | string 或 string[] | 去重键，必须引用 `fields` 中已声明的输出字段；当前取数层不去重（见 `contract_fetch_to_judge.md` §6），该键是下游合并/去重的声明式身份字段。 |
| `response` | object | 响应解析规格：`format` 必填，取值 `json` / `jsonp_assign` / `jsonp_call` / `xml_rss` / `html_list`；`json`/`jsonp_*` 需 `items_path`（点分路径，支持数组下标如 `0.listInfo.content`）；`jsonp_call` 可带 `prefix`/`suffix` 包裹壳；`html_list` 需 `item_pattern`（正则，命名组至少含 `title`/`link`/`date`）与可选 `base_url`、`encoding`。 |

**可选字段**（未列出的未知顶层字段一律忽略，保证旧引擎遇到新字段不炸）：

| 字段 | 类型 | 语义 |
|---|---|---|
| `schema_version` | int | 声明格式版本；当前为 1。 |
| `headers` | object | 附加请求头；引擎固定带 `User-Agent: OmniNexus-timeline/0.1 (...)`。 |
| `query_params` | object | GET 查询参数，值可为字面量或值规格。 |
| `form` | object | POST `application/x-www-form-urlencoded` 表单，值可为字面量或值规格。 |
| `json_body` | object | POST JSON 请求体；其中动态值用 `{"$spec": <值规格>}` 包裹。 |
| `vars` | object | 请求前计算的变量（值规格），供 URL/模板引用。 |
| `pagination` | object | 分页：`page_size_max`（正整数，每页上限）与 `start_page`（默认 0）；引擎从 `start_page` 起按页请求，直到取满 `limit` 或某页无条目。 |
| `filter.match_query` | string[] | 取数层粗筛：把这些输出字段拼接后按 `_match_query(query, text)` 过滤（非判据）。 |
| `filter.include_pattern` / `exclude_pattern` | string | 可选正则过滤（编译失败即校验失败）。 |
| `skip_if_empty` | string[] | 这些输出字段为空时跳过该条（如 bse 标题为空不产出）。 |

### 1.2 值规格（`fields` / `vars` / 请求参数共用）

- 字面量：直接写字符串/数字/布尔/null；对象形态用以下标记之一：
  `{"const": ...}`、`{"input": "query|query_plus|start|end|limit|page|page_size"}`、`{"cfg": "<key>"}`（必填）、`{"var": "url_kind|id|<vars名>"}`、`{"path": "<点分路径>", "default": ...}`、`{"template": "..."}`、`{"first_nonempty": [<值规格>...], "default": ...}`、`{"when": <值规格>, "then": <值规格>, "else": <值规格>}`、`{"concat": [<值规格>...]}`、`{"field": "<已计算的输出字段>"}`、`{"time": true}`（取 `time.source` 的结果）、`{"builtin": "now_utc"}`、`{"window_query": {"recent_days": 7}}`。
- `ops`：对值做顺序变换，允许 `clean`、`truncate(n)`、`strip`、`str`、`min(value)`、`empty_to_null`、`epoch(unit=s|ms)`、`date_struct`、`absolutize(base)`、`strip_suffix(suffix, sep)`。
- `path` 取不到或值为 null 时返回声明的 `default`；未写 `default` 返回 null。
- 未知字段忽略；未知值规格标记或未知 `op` 在运行到该源时抛 `SourceLoadError`。

### 1.3 时间字段与时区归一规则

`time` 必填三键：

| 键 | 类型 | 语义 |
|---|---|---|
| `field` | string | 输出时间字段名，必须为 `"date"`；`fields.date` 必须写 `{"time": true}`。 |
| `timezone` | string | 源时间口径，枚举 `embedded`（时间串自带时区/GMT）、`UTC`（epoch 秒/毫秒或 UTC 日期）、`Asia/Shanghai`（北京时间日历日）、`unmarked`（无时区标记，按 `contract_fetch_to_judge.md` §2 由 `parse_date` 按 UTC 解释）。 |
| `source` | 值规格 | 从条目提取时间；`epoch` 变换统一转为 `YYYY-MM-DDTHH:MM:SSZ`；`raw` 保留源字符串。 |

- `date` 只装事件时刻，`fetched_at_utc` 由引擎在抓取当场写入（`YYYY-MM-DDTHH:MM:SSZ`）；两者不得混用。
- 引擎不得在声明之外假设本地时区；源日期无时区时由 `parse_date` 按 UTC 处理（现状契约，未改判据）。

## 2. 每个源的输出字段契约

所有源产出的 raw item 必须包含下列 12 个必填键（键序按声明 `fields`；`clinicaltrials` 另带可选 `phase_hint`）：

| 字段 | 类型 | 必填 | 含义 |
|---|---|---|---|
| `source_id` | string | 是 | 稳定源标识；默认同 `id`，`google_news` 可由规则集 `source_params.google_news.source_id` 改写（如 `google_news_zh`）。 |
| `title` | string | 是 | 条目标题（已按声明做 clean/模板/后缀裁剪）。 |
| `link` | string | 是 | 原文或公告链接；缺失时为空串（下游按 `missing_url` 拒绝）。 |
| `url_kind` | string | 是 | 必须等于声明顶层 `url_kind`，且落在规则集 `data_quality.by_url_kind` 键中。 |
| `date` | string | 是 | 事件时刻，按 §1.3 提取与归一。 |
| `excerpt` | string | 是 | 摘要/正文片段（截断长度由声明 `truncate` 控制，常见 400 字符）。 |
| `excerpt_kind` | string \| null | 是 | `headline` / `summary` / `abstract` 或 `null`（由声明常量或条件给出）。 |
| `source_name` | string | 是 | 来源展示名（如 `北京证券交易所`、`Google News`）。 |
| `fetched_at_utc` | string | 是 | 抓取时刻，`{"builtin": "now_utc"}` 写入。 |
| `subject_hint` | string \| null | 是 | 主体线索（公司名/机构/代码），没有为 `null`。 |
| `action_hint` | string \| null | 是 | 动作线索（如 `policy` / `registration` / `publication`），没有为 `null`。 |
| `object` | string \| null | 是 | 对象线索（公告标题/文书标题），没有为 `null`。 |
| `phase_hint` | string \| null | 否 | 仅 `clinicaltrials` 当前使用（试验分期）。 |

**各源口径落点**：`url_kind`、`time.source`/`time.timezone`、`dedupe_key` 与特殊字段规则全部写在各自 `phase0/timeline/sources/<id>.json`，本契约不复制第二份。例：`bse.json` 用 `url_kind=official`、`time.timezone=Asia/Shanghai`、`date` 取 `publishDate` 优先；`nbs_stats.json` 同为 `official`、`Asia/Shanghai`。

## 2.1 可用源清单：`timeline.py --list-sources`

引擎提供只读能力 `python phase0/timeline/timeline.py --list-sources`：扫描 `phase0/timeline/sources/*.json`，把 `status=active` 的源以 JSON 数组输出到 stdout（每条含 `id` / `name` / `lang` / `url_kind` / `status`，中文源排在前面），`retired` 源与声明损坏的源不进入清单。该命令不需要 `--start` / `--end`。

- 桌面壳用它渲染可选源列表与语言分组，不再在代码里写死源名单；
- 运行时的 `--lang` 由所选源组推导：全为 `zh` 源得到 `zh`，全为 `en` 源得到 `en`，跨语言混选被拒绝并给出原因；
- 引擎在 `run()` 里同样校验：未知源、`retired` 源、跨语言混选、源语言与 `--lang` 不一致都以退出码 2 拒绝。

## 3. 失败码与隔离语义

失败码写进 `events.json` 的 `meta.sources_stats[<源名>].error_code`，同时保留原 `error` 字符串；按源 `try/except` 隔离，其它源继续抓取（`timeline.py` 的 `run()`）。

| 失败码 | 触发 | 适配器/引擎行为 | 进输出的位置 | 对整体 |
|---|---|---|---|---|
| `SRC_TIMEOUT` | 请求超时 | `requests.exceptions.Timeout` 向上抛 | `sources_stats[源].error_code` + `error` | 该源失败，其它源继续；`status` 转 `partial` 或 `failed` |
| `SRC_HTTP_STATUS` | HTTP 非 2xx | `resp.raise_for_status()` 抛 `HTTPError` | 同上 | 同上 |
| `SRC_NETWORK` | DNS/连接等网络错误 | `RequestException` 向上抛 | 同上 | 同上 |
| `SRC_PARSE` | JSON/JSONP/XML/HTML 解析失败 | `JSONDecodeError`/`ParseError`/`ValueError` 向上抛 | 同上 | 同上 |
| `SRC_CONFIG` | 规则集缺 `source_params.<源>.<键>` | 抛 `RulesetConfigError`，不设默认值 | 同上 | 同上 |
| `SRC_LOAD` | 声明文件缺必填键、id 与文件名不一致、JSON 损坏 | 加载期隔离为“该源专用失败函数”，调用时抛 `SourceLoadError` | 同上 | 其它源正常加载与运行 |
| 字段缺失（无失败码） | 条目缺某字段 | `path` 返回声明 `default`；`first_nonempty`/`when` 按声明回退；`skip_if_empty` 命中则丢弃该条 | 不抛异常；丢弃条目不进 `raw_items.json`，不计入 `fetched` | 不中断整体；不得静默编造值 |

- 铁律：`error_code` 与 `error` 必须同时写入，禁止静默吞异常；全部源失败时 `status=failed`、退出码 3（见 `contract_fetch_to_judge.md` §4）。
- 单源声明损坏只影响该源：`load_source_registry()` 为坏声明注册一个抛 `SourceLoadError` 的函数，不阻止其它声明加载。

## 4. 正反例声明样本（含出处）

**正例（真实声明，节选）**：出处 `phase0/timeline/sources/bse.json`（完整文件），字段映射与时间口径均符合本契约：

```json
{
  "id": "bse",
  "name": "北京证券交易所",
  "endpoint": "https://www.bse.cn/disclosureInfoController/infoResult.do",
  "method": "POST",
  "time": {"field": "date", "timezone": "Asia/Shanghai", "source": {"first_nonempty": [{"path": "publishDate", "default": ""}, {"path": "pubDate.time", "ops": [{"op": "epoch", "unit": "ms"}]}]}},
  "url_kind": "official",
  "dedupe_key": "link",
  "fields": {"source_id": {"const": "bse"}, "url_kind": {"var": "url_kind"}, "date": {"time": true}, "fetched_at_utc": {"builtin": "now_utc"}}
}
```

**正例（HTML 列表源，节选）**：出处 `phase0/timeline/sources/nbs_stats.json`，`response.format=html_list`，`item_pattern` 正则可编译且命名组含 `title`/`link`/`date`。

**反例（会被 `tests/check_source_contract.py` 拒绝）**：

```json
{"id": "bad_missing_fields", "name": "缺字段", "endpoint": "https://example.com", "method": "GET", "url_kind": "official", "dedupe_key": "link"}
```

出处：本文件 §1 必填表；缺 `response`/`time`/`fields`，校验器报 `[FAIL] ... :: 缺少必填键 ... :: 引擎 timeline.py load_source_registry 行 ...，后果：该源加载失败（SRC_LOAD）`。

```json
{"id": "bad_url_kind", "url_kind": "blog", "fields": {"url_kind": {"const": "blog"}}}
```

出处：本文件 §1 `url_kind` 约束；`blog` 不在 `rulesets/zh.json` 的 `data_quality.by_url_kind` 键中，且 `fields.url_kind` 未用 `{"var":"url_kind"}`，校验器拒绝。

```json
{"id": "bad_regex", "response": {"format": "html_list", "item_pattern": "<a href=\".*\"(?P<title>[^<]+)"}}
```

出处：本文件 §1 `response` 表；正则缺少 `link`/`date` 命名组（或编译失败），校验器拒绝，后果：该源运行到解析时抛 `SRC_PARSE`。

## 5. 与本轮实现的关系

- 引擎新增的只有通用加载、请求、解析、归一、字段映射与去重键声明；具体源实现全部在 `sources/<id>.json`。
- 取数输出回归锁：`tests/replay_sources.py` 读 `tests/fixtures/sources/<id>/response.*` 离线重放，与唯一基准 `snapshot.json` 逐字节比对；同 fixture 重放两次必须一致。快照必须带真实抓取时间（`fetched_at_utc`），占位符使快照不可重放；`snapshot.json` 同时直接作为链测试 `timeline.py --replay` 的输入，不另存第二份。
- 未改判据、规则集、`chains/*.yaml`、账本与冻结批次。
