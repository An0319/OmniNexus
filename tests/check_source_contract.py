# -*- coding: utf-8 -*-
"""数据源插件契约校验器（C2）：静态检查 phase0/timeline/sources/*.json。

用法：
    python tests/check_source_contract.py
    python tests/check_source_contract.py --source path/to/source.json

检查项（判据文本见 phase0/timeline/contract_source_plugin.md）：
- 必填键齐不齐：id/name/endpoint/method/fields/time/url_kind/dedupe_key/response；
- id 与文件名 stem 一致；
- 输出字段名是否在契约里（必填 12 键，可选 phase_hint）；
- 值规格标记、变换 op、引用字段（field）是否在契约词汇内且已先算；
- url_kind 是否在规则集 data_quality.by_url_kind 的键中，且 fields.url_kind 用 {"var":"url_kind"}；
- 正则能否编译（response.item_pattern 与任意 *_pattern/regex 键）；
- 类型检查（字符串/对象/数组/数字/布尔分型，不把 bool 当 int）。

报错格式：`[FAIL] 文件 :: JSON 路径 :: 原因（含引擎行号与后果）`。
退出码：0 全部通过；1 契约违反；2 文件读取或 JSON 解析失败。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES_DIR = ROOT / "phase0" / "timeline" / "sources"
RULESET_DIR = ROOT / "phase0" / "timeline" / "rulesets"
ENGINE_PATH = ROOT / "phase0" / "timeline" / "timeline.py"
ENGINE_REL = "phase0/timeline/timeline.py"

REQUIRED_KEYS = ["id", "name", "endpoint", "method", "fields", "time", "url_kind", "dedupe_key", "response"]
REQUIRED_OUTPUT_FIELDS = [
    "source_id", "title", "link", "url_kind", "date", "excerpt",
    "excerpt_kind", "source_name", "fetched_at_utc", "subject_hint", "action_hint", "object",
]
OPTIONAL_OUTPUT_FIELDS = ["phase_hint"]
INPUTS = {"query", "query_plus", "start", "end", "limit", "page", "page_size"}
SPEC_MARKERS = {
    "const", "input", "cfg", "var", "path", "template", "first_nonempty",
    "when", "concat", "field", "time", "builtin", "window_query",
}
SPEC_EXTRA = {"ops", "default", "then", "else"}
OPS = {"clean", "truncate", "strip", "str", "min", "empty_to_null", "epoch", "date_struct", "absolutize", "strip_suffix"}
TIMEZONES = {"embedded", "UTC", "Asia/Shanghai", "unmarked"}
FORMATS = {"json", "jsonp_assign", "jsonp_call", "xml_rss", "html_list"}
METHODS = {"GET", "POST"}
PLUGIN_PROTOCOL = "mnx-plugin/1"

_ENGINE_LINES = None


def engine_ref(snippet: str) -> str:
    global _ENGINE_LINES
    if _ENGINE_LINES is None:
        try:
            _ENGINE_LINES = ENGINE_PATH.read_text(encoding="utf-8").splitlines()
        except OSError:
            _ENGINE_LINES = []
    for idx, line in enumerate(_ENGINE_LINES):
        if snippet in line:
            return "%s:%d" % (ENGINE_REL, idx + 1)
    return ENGINE_REL


def type_name(value) -> str:
    if isinstance(value, bool):
        return "布尔"
    if isinstance(value, str):
        return "字符串"
    if isinstance(value, int):
        return "数字"
    if isinstance(value, float):
        return "数字"
    if isinstance(value, list):
        return "数组"
    if isinstance(value, dict):
        return "对象"
    if value is None:
        return "null"
    return type(value).__name__


def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class Validator:
    def __init__(self, path: Path, rel: str, url_kinds: dict, cfg_keys: dict):
        self.path = path
        self.rel = rel
        self.url_kinds = url_kinds
        self.cfg_keys = cfg_keys
        self.errors: list[str] = []

    def fail(self, jpath: str, reason: str) -> None:
        self.errors.append("[FAIL] %s :: %s :: %s" % (self.rel, jpath, reason))

    def type_error(self, jpath: str, expected: str, value, usage: str) -> None:
        got = type_name(value)
        if got != expected:
            self.fail(jpath, "类型应为%s，实际是%s；%s" % (expected, got, usage))

    def check_string(self, jpath: str, value, usage: str, nonempty: bool = False) -> bool:
        if not isinstance(value, str):
            self.fail(jpath, "类型应为字符串，实际是%s；%s" % (type_name(value), usage))
            return False
        if nonempty and not value:
            self.fail(jpath, "不能为空字符串；%s" % usage)
            return False
        return True

    def check_regex(self, jpath: str, pattern: str, flags: int = 0) -> None:
        try:
            re.compile(pattern, flags)
        except re.error as exc:
            self.fail(
                jpath,
                "正则无法编译（%s）；引擎 %s 解析该源时会抛 SRC_PARSE，整源抓取失败"
                % (exc, engine_ref("def _parse_response(")),
            )

    def check_spec(self, jpath: str, spec, declared_vars: set, fields_order: list, field_pos: int) -> None:
        if not isinstance(spec, dict):
            return
        markers = [k for k in SPEC_MARKERS if k in spec]
        extra = [k for k in spec.keys() if k not in SPEC_MARKERS and k not in SPEC_EXTRA]
        if extra:
            self.fail(
                jpath,
                "值规格出现契约外字段 %s；引擎 %s 不认它，字段映射结果可能与预期不符"
                % (extra, engine_ref("def _eval_spec(")),
            )
        if len(markers) != 1:
            self.fail(
                jpath,
                "值规格必须且只能有一个标记（const/input/cfg/var/path/template/first_nonempty/when/concat/field/time/builtin/window_query），实际 %s；引擎 %s 会把它当字面量原样返回"
                % (markers or "无", engine_ref("def _eval_spec(")),
            )
            return
        marker = markers[0]
        if marker == "const":
            pass
        elif marker == "input":
            val = spec["input"]
            if not isinstance(val, str) or val not in INPUTS:
                self.fail(
                    jpath + ".input",
                    "input 取值 %r 不在契约词表 %s；引擎 %s 返回 None，输出字段会变空"
                    % (val, sorted(INPUTS), engine_ref("ctx[\"inputs\"].get(spec[\"input\"])")),
                )
        elif marker == "cfg":
            val = spec["cfg"]
            if self.check_string(jpath + ".cfg", val, "cfg 引用规则集 source_params 的键", nonempty=True):
                sid = self.path.stem
                if val not in self.cfg_keys.get(sid, set()):
                    self.fail(
                        jpath + ".cfg",
                        "规则集 source_params.%s 里没有任何语言定义键 %s；引擎 %s 会抛 RulesetConfigError（SRC_CONFIG）"
                        % (sid, val, engine_ref("def _need(")),
                    )
        elif marker == "var":
            val = spec["var"]
            if not isinstance(val, str) or (val not in {"url_kind", "id"} and val not in declared_vars):
                self.fail(
                    jpath + ".var",
                    "var=%r 不在引擎内置变量 {url_kind,id} 或本文件 vars 中；引擎 %s 返回 None"
                    % (val, engine_ref("ctx[\"vars\"].get(spec[\"var\"])")),
                )
        elif marker == "path":
            self.check_string(jpath + ".path", spec["path"], "条目字段路径", nonempty=True)
        elif marker == "template":
            if self.check_string(jpath + ".template", spec["template"], "URL/文本模板", nonempty=True):
                for name in re.findall(r"\{([^{}]+)\}", spec["template"]):
                    if name.startswith("cfg."):
                        key = name[4:]
                        sid = self.path.stem
                        if not key or key not in self.cfg_keys.get(sid, set()):
                            self.fail(
                                jpath + ".template",
                                "占位符 {%s} 的规则集参数键不在 source_params.%s 中；引擎 %s 会抛 RulesetConfigError"
                                % (name, sid, engine_ref("def _need(")),
                            )
        elif marker == "first_nonempty":
            branches = spec["first_nonempty"]
            if not isinstance(branches, list) or not branches:
                self.fail(
                    jpath + ".first_nonempty",
                    "必须是至少一项的数组；引擎 %s 遍历时抛 TypeError，整源失败"
                    % engine_ref("for branch in spec[\"first_nonempty\"]:"),
                )
            else:
                for i, branch in enumerate(branches):
                    self.check_spec("%s.first_nonempty[%d]" % (jpath, i), branch, declared_vars, fields_order, field_pos)
        elif marker == "when":
            for sub in ("when", "then", "else"):
                if sub not in spec:
                    self.fail(
                        jpath,
                        "when 规格缺少 %s；引擎 %s 按 null 处理，字段会落空" % (sub, engine_ref("elif \"when\" in spec:")),
                    )
                else:
                    self.check_spec(jpath + "." + sub, spec[sub], declared_vars, fields_order, field_pos)
        elif marker == "concat":
            parts = spec["concat"]
            if not isinstance(parts, list) or not parts:
                self.fail(
                    jpath + ".concat",
                    "必须是至少一项的数组；引擎 %s 遍历时抛 TypeError" % engine_ref("for branch in spec[\"concat\"]:"),
                )
            else:
                for i, part in enumerate(parts):
                    self.check_spec("%s.concat[%d]" % (jpath, i), part, declared_vars, fields_order, field_pos)
        elif marker == "field":
            val = spec["field"]
            if not isinstance(val, str) or val not in fields_order:
                self.fail(
                    jpath + ".field",
                    "引用输出字段 %r 不在本文件 fields 中；引擎 %s 取到 None，输出字段为空"
                    % (val, engine_ref("value = computed.get(spec[\"field\"])")),
                )
            elif fields_order.index(val) >= field_pos:
                self.fail(
                    jpath + ".field",
                    "引用输出字段 %r 不在它之前计算；引擎 %s 此时 computed 里还没有它，取到 None"
                    % (val, engine_ref("value = computed.get(spec[\"field\"])")),
                )
        elif marker == "time":
            if spec["time"] is not True:
                self.fail(
                    jpath + ".time",
                    "time 标记必须为 true；引擎 %s 取 time.source 结果，否则字段为空" % engine_ref("elif \"time\" in spec:"),
                )
        elif marker == "builtin":
            if spec["builtin"] != "now_utc":
                self.fail(
                    jpath + ".builtin",
                    "builtin=%r 不在契约词表 {'now_utc'}；引擎 %s 抛 SourceLoadError"
                    % (spec["builtin"], engine_ref("if spec[\"builtin\"] == \"now_utc\":")),
                )
        elif marker == "window_query":
            cfg = spec["window_query"]
            if not isinstance(cfg, dict):
                self.fail(jpath + ".window_query", "必须是对象；引擎 %s 读取 recent_days 时抛 TypeError" % engine_ref("elif \"window_query\" in spec:"))
            else:
                rd = cfg.get("recent_days", 7)
                if not is_int(rd) or rd <= 0:
                    self.fail(
                        jpath + ".window_query.recent_days",
                        "recent_days 必须是正整数，实际 %r；引擎 %s 的窗口分支会异常"
                        % (rd, engine_ref("elif \"window_query\" in spec:")),
                    )
        if "ops" in spec:
            self.check_ops(jpath + ".ops", spec["ops"], declared_vars, fields_order, field_pos)

    def check_ops(self, jpath: str, ops, declared_vars: set, fields_order: list, field_pos: int) -> None:
        if not isinstance(ops, list):
            self.fail(jpath, "ops 必须是数组；引擎 %s 遍历时抛 TypeError" % engine_ref("for op in ops or []:"))
            return
        for i, op in enumerate(ops):
            p = "%s[%d]" % (jpath, i)
            if isinstance(op, str):
                name = op
                param = {}
            elif isinstance(op, dict):
                name = op.get("op")
                param = op
            else:
                self.fail(p, "op 必须是字符串或对象；引擎 %s 读取 op 时抛 AttributeError" % engine_ref("for op in ops or []:"))
                continue
            if name not in OPS:
                self.fail(
                    p,
                    "未知变换 op=%r，不在契约词表 %s；引擎 %s 抛 SourceLoadError，整源失败"
                    % (name, sorted(OPS), engine_ref("raise SourceLoadError(\"未知变换 op：\"")),
                )
                continue
            if name == "truncate":
                n = param.get("n")
                if not is_int(n) or n <= 0:
                    self.fail(p + ".n", "truncate.n 必须是正整数，实际 %r；引擎 %s 切片会报错或截成空串" % (n, engine_ref("elif name == \"truncate\":")))
            elif name == "min":
                v = param.get("value")
                if not is_num(v):
                    self.fail(p + ".value", "min.value 必须是数字，实际 %r；引擎 %s 比较时抛 TypeError" % (v, engine_ref("elif name == \"min\":")))
            elif name == "epoch":
                unit = param.get("unit", "s")
                if unit not in {"s", "ms"}:
                    self.fail(p + ".unit", "epoch.unit 只能是 s 或 ms，实际 %r；引擎 %s 不会换算毫秒" % (unit, engine_ref("elif name == \"epoch\":")))
            elif name == "absolutize":
                self.check_string(p + ".base", param.get("base"), "absolutize.base 相对链接前缀", nonempty=True)
            elif name == "strip_suffix":
                if "suffix" not in param:
                    self.fail(p, "strip_suffix 缺少 suffix；引擎 %s 读取时抛 KeyError" % engine_ref("elif name == \"strip_suffix\":"))
                else:
                    self.check_spec(p + ".suffix", param["suffix"], declared_vars, fields_order, field_pos)
                sep = param.get("sep", "")
                if not isinstance(sep, str):
                    self.fail(p + ".sep", "strip_suffix.sep 必须是字符串；引擎 %s 拼接时抛 TypeError" % engine_ref("elif name == \"strip_suffix\":"))

    def check_json_body(self, jpath: str, value, declared_vars: set, fields_order: list, field_pos: int) -> None:
        if isinstance(value, dict):
            if set(value.keys()) == {"$spec"}:
                self.check_spec(jpath + ".$spec", value["$spec"], declared_vars, fields_order, field_pos)
                return
            for k, v in value.items():
                self.check_json_body(jpath + "." + str(k), v, declared_vars, fields_order, field_pos)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                self.check_json_body("%s[%d]" % (jpath, i), v, declared_vars, fields_order, field_pos)

    def check_map(self, jpath: str, value, declared_vars: set, fields_order: list, field_pos: int) -> None:
        if not isinstance(value, dict):
            self.fail(jpath, "必须是对象；引擎 %s 遍历时抛 TypeError" % engine_ref("def _eval_map("))
            return
        for k, v in value.items():
            if isinstance(v, dict):
                self.check_spec(jpath + "." + str(k), v, declared_vars, fields_order, field_pos)

    def check_regex_walk(self, jpath: str, value) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                sub = jpath + "." + str(k)
                if isinstance(v, str) and (k == "item_pattern" or k.endswith("_pattern") or k == "regex"):
                    flags = re.S if k == "item_pattern" else 0
                    self.check_regex(sub, v, flags)
                self.check_regex_walk(sub, v)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                self.check_regex_walk("%s[%d]" % (jpath, i), v)

    def validate(self, data) -> list[str]:
        if not isinstance(data, dict):
            self.fail("$", "顶层必须是 JSON 对象；引擎 %s 加载该源时抛 SourceLoadError" % engine_ref("if not isinstance(spec, dict):"))
            return self.errors

        for key in REQUIRED_KEYS:
            if key not in data:
                self.fail(
                    "$." + key,
                    "缺少必填键 %s；引擎 %s 加载该源时抛 SourceLoadError（SRC_LOAD），该源不可用"
                    % (key, engine_ref("for key in (\"endpoint\", \"method\", \"response\", \"fields\", \"time\", \"url_kind\"):")),
                )

        if "schema_version" in data and not is_int(data["schema_version"]):
            self.fail("$.schema_version", "schema_version 必须是数字；契约当前为 1")
        if data.get("protocol") != PLUGIN_PROTOCOL:
            self.fail(
                "$.protocol",
                "必须为 %s（缺失或不支持时宿主拒绝 PLUGIN_PROTOCOL_UNSUPPORTED）" % PLUGIN_PROTOCOL,
            )
        if not isinstance(data.get("default_enabled"), bool):
            self.fail("$.default_enabled", "必须是布尔（启停表未记录时读取）")

        if "id" in data:
            if self.check_string("$.id", data["id"], "源唯一标识", nonempty=True):
                if data["id"] != self.path.stem:
                    self.fail(
                        "$.id",
                        "id=%r 与文件名 stem %r 不一致；引擎 %s 抛 ValueError 并隔离该源（SRC_LOAD）"
                        % (data["id"], self.path.stem, engine_ref("if spec[\"id\"] != source_id:")),
                    )
        if "name" in data:
            self.check_string("$.name", data["name"], "源展示名", nonempty=True)
        if "endpoint" in data:
            self.check_string("$.endpoint", data["endpoint"], "请求 URL 模板", nonempty=True)
        if "method" in data:
            if data["method"] not in METHODS:
                self.fail(
                    "$.method",
                    "method=%r 不在 %s；引擎 %s 抛 SourceLoadError，整源失败"
                    % (data["method"], sorted(METHODS), engine_ref("raise SourceLoadError(\"不支持的 method：\"")),
                )

        declared_vars = set()
        if "vars" in data:
            if not isinstance(data["vars"], dict):
                self.fail("$.vars", "vars 必须是对象；引擎 %s 遍历时抛 TypeError" % engine_ref("for name, vspec in (spec.get(\"vars\") or {}).items():"))
            else:
                declared_vars = set(str(k) for k in data["vars"].keys())

        fields = data.get("fields")
        fields_order = list(fields.keys()) if isinstance(fields, dict) else []
        if "fields" in data and not isinstance(fields, dict):
            self.fail("$.fields", "fields 必须是对象；引擎 %s 遍历时抛 TypeError" % engine_ref("for field_name, field_spec in fields.items():"))

        if "vars" in data and isinstance(data["vars"], dict):
            for name, vspec in data["vars"].items():
                self.check_spec("$.vars." + str(name), vspec, declared_vars, fields_order, 0)

        if isinstance(fields, dict):
            for name in REQUIRED_OUTPUT_FIELDS:
                if name not in fields:
                    self.fail(
                        "$.fields." + name,
                        "缺少契约必填输出字段 %s；下游 build_event 读不到该键会按缺失处理"
                        % name,
                    )
            allowed_outputs = set(REQUIRED_OUTPUT_FIELDS) | set(OPTIONAL_OUTPUT_FIELDS)
            for name in fields.keys():
                if name not in allowed_outputs:
                    self.fail(
                        "$.fields." + str(name),
                        "输出字段 %r 不在契约输出字段表中；下游只认契约字段，新增字段须先改契约" % name,
                    )
            for idx, (name, spec) in enumerate(fields.items()):
                if not isinstance(spec, dict):
                    self.fail(
                        "$.fields." + str(name),
                        "字段映射必须是值规格对象，实际是%s；引擎 %s 会原样输出该字面量"
                        % (type_name(spec), engine_ref("for field_name, field_spec in fields.items():")),
                    )
                    continue
                self.check_spec("$.fields." + str(name), spec, declared_vars, fields_order, idx)
            if fields.get("url_kind") != {"var": "url_kind"}:
                self.fail(
                    "$.fields.url_kind",
                    "必须写 {\"var\": \"url_kind\"} 引用顶层 url_kind；否则出现两个打架的值（R29）",
                )
            if fields.get("date") != {"time": True}:
                self.fail(
                    "$.fields.date",
                    "必须写 {\"time\": true} 引用 time 段；否则时间口径绕开契约",
                )

        if "time" in data:
            time_cfg = data["time"]
            if not isinstance(time_cfg, dict):
                self.fail("$.time", "time 必须是对象；引擎 %s 读取 time.source 时抛 TypeError" % engine_ref("time_spec = (spec.get(\"time\") or {}).get(\"source\""))
            else:
                for key in ("field", "timezone", "source"):
                    if key not in time_cfg:
                        self.fail("$.time." + key, "time 缺少必填键 %s；引擎 %s 取不到时间口径" % (key, engine_ref("time_spec = (spec.get(\"time\") or {}).get(\"source\"")))
                if time_cfg.get("field") != "date":
                    self.fail("$.time.field", "time.field 必须为 \"date\"，实际 %r；契约只允许 date 作为事件时刻字段" % time_cfg.get("field"))
                if time_cfg.get("timezone") not in TIMEZONES:
                    self.fail(
                        "$.time.timezone",
                        "timezone=%r 不在契约枚举 %s；跨时区日期会被解释错"
                        % (time_cfg.get("timezone"), sorted(TIMEZONES)),
                    )
                if "source" in time_cfg:
                    self.check_spec("$.time.source", time_cfg["source"], declared_vars, fields_order, 0)
                extra = [k for k in time_cfg.keys() if k not in {"field", "timezone", "source"}]
                if extra:
                    self.fail("$.time", "time 出现契约外字段 %s；引擎忽略它们，时间口径可能未生效" % extra)

        if "response" in data:
            resp = data["response"]
            if not isinstance(resp, dict):
                self.fail("$.response", "response 必须是对象；引擎 %s 读取 format 时抛 AttributeError" % engine_ref("def _parse_response("))
            else:
                fmt = resp.get("format")
                if fmt not in FORMATS:
                    self.fail(
                        "$.response.format",
                        "format=%r 不在 %s；引擎 %s 抛 SourceLoadError（SRC_PARSE）"
                        % (fmt, sorted(FORMATS), engine_ref("raise SourceLoadError(\"未知响应格式：\"")),
                    )
                if fmt in {"json", "jsonp_assign", "jsonp_call"}:
                    if "items_path" not in resp or not isinstance(resp.get("items_path"), str):
                        self.fail("$.response.items_path", "format=%s 需要字符串 items_path；引擎 %s 取不到条目列表" % (fmt, engine_ref("items = _extract_path(payload, resp_spec.get(\"items_path\", \"\"), [])")))
                if fmt == "jsonp_call":
                    for key in ("prefix", "suffix"):
                        if key in resp and not isinstance(resp[key], str):
                            self.fail("$.response." + key, "jsonp_call.%s 必须是字符串" % key)
                if fmt == "html_list":
                    pat = resp.get("item_pattern")
                    if not isinstance(pat, str) or not pat:
                        self.fail("$.response.item_pattern", "html_list 需要非空正则 item_pattern；引擎 %s 抛 KeyError（SRC_PARSE）" % engine_ref("pattern = resp_spec[\"item_pattern\"]"))
                    else:
                        self.check_regex("$.response.item_pattern", pat, re.S)
                        try:
                            groups = set(re.compile(pat, re.S).groupindex.keys())
                        except re.error:
                            groups = set()
                        for g in ("title", "link", "date"):
                            if g not in groups:
                                self.fail(
                                    "$.response.item_pattern",
                                    "命名组缺少 (?P<%s>...)；引擎 %s 的字段映射取不到该键，输出字段为空" % (g, engine_ref("row = dict(match.groupdict())")),
                                )
                    if "base_url" in resp:
                        self.check_string("$.response.base_url", resp["base_url"], "相对链接基址")
                    if "encoding" in resp:
                        self.check_string("$.response.encoding", resp["encoding"], "响应解码编码")
                extra = [k for k in resp.keys() if k not in {"format", "items_path", "prefix", "suffix", "item_pattern", "base_url", "encoding"}]
                if extra:
                    self.fail("$.response", "response 出现契约外字段 %s；引擎忽略它们" % extra)

        if "url_kind" in data:
            if self.check_string("$.url_kind", data["url_kind"], "载体类型", nonempty=True):
                uk = data["url_kind"]
                if uk not in self.url_kinds:
                    self.fail(
                        "$.url_kind",
                        "url_kind=%r 不在规则集 data_quality.by_url_kind 键 %s 中；引擎 %s 会落回 default（unverified），载体质量降级"
                        % (uk, sorted(self.url_kinds), engine_ref("return (cfg.get(\"by_url_kind\") or {}).get(url_kind")),
                    )

        if "dedupe_key" in data and isinstance(fields, dict):
            dk = data["dedupe_key"]
            keys = [dk] if isinstance(dk, str) else dk
            if isinstance(dk, str) and not dk:
                self.fail("$.dedupe_key", "dedupe_key 不能为空字符串")
            elif not isinstance(dk, (str, list)) or not keys or not all(isinstance(k, str) and k for k in keys):
                self.fail("$.dedupe_key", "dedupe_key 必须是字符串或非空字符串数组，实际 %r" % (dk,))
            else:
                for k in keys:
                    if k not in fields:
                        self.fail(
                            "$.dedupe_key",
                            "去重键 %r 不在 fields 输出字段中；下游合并找不到该字段" % k,
                        )

        if "headers" in data:
            hdr = data["headers"]
            if not isinstance(hdr, dict):
                self.fail("$.headers", "headers 必须是对象")
            else:
                for k, v in hdr.items():
                    if not isinstance(k, str) or not isinstance(v, str):
                        self.fail("$.headers." + str(k), "headers 的键和值都必须是字符串；引擎 %s 直接传给 requests" % engine_ref("headers.update(spec.get(\"headers\") or {})"))

        if "query_params" in data:
            self.check_map("$.query_params", data["query_params"], declared_vars, fields_order, 0)
        if "form" in data:
            self.check_map("$.form", data["form"], declared_vars, fields_order, 0)
        if "json_body" in data:
            self.check_json_body("$.json_body", data["json_body"], declared_vars, fields_order, 0)

        if "pagination" in data:
            pg = data["pagination"]
            if not isinstance(pg, dict):
                self.fail("$.pagination", "pagination 必须是对象；引擎 %s 读取 page_size_max 时抛 TypeError" % engine_ref("page_size = min(limit, int(pagination.get(\"page_size_max\", limit)))"))
            else:
                extra = [k for k in pg.keys() if k not in {"page_size_max", "start_page"}]
                if extra:
                    self.fail("$.pagination", "pagination 出现契约外字段 %s；引擎忽略它们" % extra)
                if "page_size_max" in pg and (not is_int(pg["page_size_max"]) or pg["page_size_max"] <= 0):
                    self.fail("$.pagination.page_size_max", "page_size_max 必须是正整数；引擎 %s 除零或 min 比较异常" % engine_ref("page_size = min(limit, int(pagination.get(\"page_size_max\", limit)))"))
                if "start_page" in pg and (not is_int(pg["start_page"]) or pg["start_page"] < 0):
                    self.fail("$.pagination.start_page", "start_page 必须是 >=0 的整数")

        if "filter" in data:
            flt = data["filter"]
            if not isinstance(flt, dict):
                self.fail("$.filter", "filter 必须是对象；引擎 %s 读取 match_query 时抛 AttributeError" % engine_ref("flt = spec.get(\"filter\") or {}"))
            else:
                extra = [k for k in flt.keys() if k not in {"match_query", "include_pattern", "exclude_pattern"}]
                if extra:
                    self.fail("$.filter", "filter 出现契约外字段 %s；引擎忽略它们" % extra)
                if "match_query" in flt:
                    mq = flt["match_query"]
                    if not isinstance(mq, list) or not mq or not all(isinstance(k, str) for k in mq):
                        self.fail("$.filter.match_query", "match_query 必须是非空字符串数组；引擎 %s 遍历时异常" % engine_ref("text = \"\".join(str(computed.get(k) or \"\") for k in flt[\"match_query\"])"))
                    else:
                        for k in mq:
                            if k not in fields_order:
                                self.fail("$.filter.match_query", "match_query 引用输出字段 %r 不在 fields 中；拼出的文本会缺该字段" % k)
                for key in ("include_pattern", "exclude_pattern"):
                    if key in flt:
                        self.check_string("$.filter." + key, flt[key], "过滤正则", nonempty=True)

        if "skip_if_empty" in data:
            sk = data["skip_if_empty"]
            if not isinstance(sk, list) or not all(isinstance(k, str) for k in sk):
                self.fail("$.skip_if_empty", "skip_if_empty 必须是字符串数组；引擎 %s 遍历时异常" % engine_ref("for field_name in spec.get(\"skip_if_empty\") or []:"))
            else:
                for k in sk:
                    if k not in fields_order:
                        self.fail("$.skip_if_empty", "skip_if_empty 引用输出字段 %r 不在 fields 中；跳过条件永远取不到值" % k)

        self.check_regex_walk("$", data)
        return self.errors


def load_url_kinds() -> tuple[dict, dict]:
    """返回 (url_kind -> 规则集文件列表, source_id -> 所有语言出现过的 cfg 键集合)。"""
    url_kinds: dict = {}
    cfg_keys: dict = {}
    if not RULESET_DIR.is_dir():
        return url_kinds, cfg_keys
    for path in sorted(RULESET_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        dq = data.get("data_quality") or {}
        for kind in (dq.get("by_url_kind") or {}).keys():
            url_kinds.setdefault(kind, []).append(path.name)
        for sid, params in (data.get("source_params") or {}).items():
            if isinstance(params, dict):
                cfg_keys.setdefault(sid, set()).update(params.keys())
    return url_kinds, cfg_keys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="数据源插件契约校验器（C2）")
    ap.add_argument("--source", action="append", default=None, help="只检查指定声明文件（可重复）")
    args = ap.parse_args(argv)

    if args.source:
        paths = [Path(p) for p in args.source]
    else:
        paths = sorted(SOURCES_DIR.glob("*.json")) if SOURCES_DIR.is_dir() else []
    if not paths:
        print("[ERROR] 没有找到源声明文件：%s" % SOURCES_DIR)
        return 2

    url_kinds, cfg_keys = load_url_kinds()
    if not url_kinds:
        print("[FAIL] rulesets :: data_quality.by_url_kind :: 没有任何规则集定义 url_kind 词表，无法校验 url_kind")
        return 1

    total_errors = 0
    parse_errors = 0
    for path in paths:
        try:
            rel = str(path.resolve().relative_to(ROOT)).replace("\\", "/")
        except ValueError:
            rel = str(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print("[FAIL] %s :: $ :: 文件读取或 JSON 解析失败：%s" % (rel, exc))
            parse_errors += 1
            continue
        validator = Validator(path, rel, url_kinds, cfg_keys)
        errors = validator.validate(data)
        if errors:
            for err in errors:
                print(err)
            total_errors += len(errors)
        else:
            print("[OK] %s 通过源插件契约校验" % rel)

    if parse_errors:
        return 2
    if total_errors:
        print("[FAIL] 共 %d 处违反源插件契约" % total_errors)
        return 1
    print("[OK] %d 个源声明全部通过源插件契约校验" % len(paths))
    return 0


if __name__ == "__main__":
    sys.exit(main())
