# -*- coding: utf-8 -*-
"""规则集契约校验器（C2）：加载前静态检查规则集 JSON 的键、类型、引用与正则。

用法：
    python tests/check_ruleset_contract.py
        默认检查 phase0/timeline/rulesets/ 下全部 *.json（当前 zh.json / en.json）。
    python tests/check_ruleset_contract.py --ruleset path/to/ruleset.json
        只检查指定文件（可重复给多次）。

检查项：
- 必需顶层键：lang/actions/action_patterns/value_patterns/subject/gates/tokenize/
  dedupe/reject_codes；
- 可选段（r3/filters/view/future_commitment/procedural_disclosure/
  proposal_disclosure/statistical_release/samples 等）只要出现，就检查其内部被引擎
  直接读取的键；条件依赖也检查（例如配了 marker_pattern 才启用的段，必须带齐
  解析它所需的 split/min_len 等键）；
- 引用有效性：filters[].key 与各段 reject_code 必须在 reject_codes 里，skip_key
  必须在 filters[].key 里，样本 expect.code 必须落在 reject_codes 的取值中；
- 正则可编译；
- 类型检查（字符串/数字/布尔/数组/对象分型，不把 bool 当 int）。

每条报错都带「文件 + JSON 路径 + 引擎哪一行会用到它、缺了会怎样」。

退出码（与 tests/check_ruleset_samples.py 同约定）：
    0 全部通过；1 规则集违反契约；2 文件读取或 JSON 解析失败。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULESET_DIR = ROOT / "phase0" / "timeline" / "rulesets"
ENGINE_PATH = ROOT / "phase0" / "timeline" / "timeline.py"
ENGINE_REL = "phase0/timeline/timeline.py"

# 引擎片段用于定位 timeline.py 行号。独立成常量，避免在 f-string 表达式内写反斜杠：
# Python 3.11 不允许 f-string 表达式部分含反斜杠（PEP 701 仅 3.12+ 支持），
# 而项目声明下限与 CI 均为 3.11。
SNIP_ACTION_PATTERNS = 'for action, pats in data["action_patterns"]'
SNIP_ACTION_NOT_IN_ACTIONS = 'if ev.get("action") not in rs.actions:'
SNIP_VALUE_PATTERNS = 'for p in data["value_patterns"]'
SNIP_UNIT_GROUP = 'unit = m.group(cfg["unit_group"]).lower()'
SNIP_FILTERS = 'for f in data.get("filters", [])'
SNIP_FILTER_KEY = '"key": f["key"]'
SNIP_FILTER_PATTERN = '"pattern": re.compile(f["pattern"], re.I)'
SNIP_SUBJECT = 's = data["subject"]'
SNIP_GATES = 'self.gates = data["gates"]'
SNIP_SUBJECT_FIRST_CHAR = 'not re.match(g["subject_first_char"], cand)'
SNIP_TOKENIZE = 'self.tokenize = data["tokenize"]'
SNIP_TOKENIZE_PATTERN = 'words = re.findall(rs.tokenize["pattern"], title.lower())'
SNIP_DEDUPE = 'self.dedupe = data["dedupe"]'
SNIP_MERGE_SOURCES = 'if a.get("_source_id") not in cfg["merge_sources"]'
SNIP_DAY_TOLERANCE = 'abs((d1 - d2).days) > cfg["day_tolerance"]'
SNIP_JACCARD_MIN = 'inter / union >= cfg["jaccard_min"]'
SNIP_R3 = 'r3 = data.get("r3") or {}'
SNIP_FC = 'fc = data.get("future_commitment") or {}'
SNIP_FC_REJECT_CODE = '"reject_code": fc["reject_code"]'
SNIP_RS_FC_REJECT_CODE = 'rs.future_commitment["reject_code"]'
SNIP_FC_SKIP_KEY = '"skip_key": fc["skip_key"]'
SNIP_FC_HEAD_SPLIT = 'cfg["head_split"].split(title)'
SNIP_HEAD_MIN_LEN = 'cfg["head_min_len"] <= len(head)'
SNIP_PD = 'pd = data.get("procedural_disclosure") or {}'
SNIP_PD_REJECT_CODE = '"reject_code": pd["reject_code"]'
SNIP_RS_PD_REJECT_CODE = 'rs.procedural_disclosure["reject_code"]'
SNIP_PP = 'pp = data.get("proposal_disclosure") or {}'
SNIP_PP_ACTION = '"action": pp["action"]'
SNIP_PP_SKIP_KEY = '"skip_key": pp["skip_key"]'
SNIP_PP_HEAD_PREFIX_SPLIT = 'cfg["head_prefix_split"].split(prefix)'
SNIP_PP_HEAD_SPLIT = 'cfg["head_split"].split(head)'
SNIP_TAIL_CHAR_PATTERN = 'cfg["tail_char_pattern"].findall(tail)'
SNIP_ST = 'st = data.get("statistical_release") or {}'
SNIP_ST_REJECT_CODE = '"reject_code": st["reject_code"]'
SNIP_RS_ST_REJECT_CODE = 'rs.statistical_release["reject_code"]'
SNIP_VIEW = 'view = data.get("view") or {}'
SNIP_VIEW_LABELS = '"labels": view["labels"]'
SNIP_CFG_LABELS_YES = 'cfg["labels"]["yes"]'
SNIP_QUOTE_PAIRS = '[tuple(p) for p in view.get("quote_pairs", [])]'
SNIP_OBJECT_FALLBACK = 'len(cfg["object_char_pattern"].findall(core)) >= cfg["object_fallback_min_chars"]'
SNIP_EXCLUSIONS = 'for x in view.get("exclusions", [])'
SNIP_X_KEY_PATTERN = '(x["key"], re.compile(x["pattern"], re.I))'

_ENGINE_LINES: list[str] | None = None

TYPE_NAMES = {
    str: "字符串",
    bool: "布尔",
    int: "数字",
    float: "数字",
    list: "数组",
    dict: "对象",
}


def _engine_lines() -> list[str]:
    global _ENGINE_LINES
    if _ENGINE_LINES is None:
        try:
            _ENGINE_LINES = ENGINE_PATH.read_text(encoding="utf-8").splitlines()
        except OSError:
            _ENGINE_LINES = []
    return _ENGINE_LINES


def _enclosing_func(lines: list[str], idx: int) -> str | None:
    for j in range(idx, -1, -1):
        m = re.match(r"^\s*def\s+(\w+)", lines[j])
        if m:
            name = m.group(1)
            if lines[j].startswith((" ", "\t")):
                for k in range(j, -1, -1):
                    cm = re.match(r"^class\s+(\w+)", lines[k])
                    if cm:
                        return f"{cm.group(1)}.{name}"
            return name
    return None


def engine_ref(snippet: str, func: str | None = None) -> str:
    """在 timeline.py 里定位片段所在行，返回「路径:行号 函数名」；找不到退回文件路径。"""
    lines = _engine_lines()
    start, end = 0, len(lines)
    if func:
        for idx, line in enumerate(lines):
            if re.match(rf"^\s*def {re.escape(func)}\(", line):
                start = idx
                end = len(lines)
                for j in range(idx + 1, len(lines)):
                    if re.match(r"^(def|class)\s", lines[j]):
                        end = j
                        break
                break
    for idx in range(start, end):
        if snippet in lines[idx]:
            fn = _enclosing_func(lines, idx)
            loc = f"{ENGINE_REL}:{idx + 1}"
            return f"{loc} {fn}" if fn else loc
    return ENGINE_REL


def type_name(value) -> str:
    for typ, name in TYPE_NAMES.items():
        if type(value) is typ:
            return name
    return type(value).__name__


def is_str(value) -> bool:
    return isinstance(value, str)


def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_bool(value) -> bool:
    return isinstance(value, bool)


class ContractValidator:
    def __init__(self, data, label: str):
        self.data = data
        self.label = label
        self.errors: list[tuple[str, str]] = []

    def add(self, path: str, message: str) -> None:
        self.errors.append((path, message))

    # ------------------------------------------------------------ 基础断言

    def type_error(self, path: str, want: str, value, usage: str) -> None:
        self.add(path, f"类型错误：应为{want}，实际是{type_name(value)}（{usage}）")

    def require_key(self, container: dict, key: str, path: str, message: str) -> bool:
        if key not in container:
            self.add(path, message)
            return False
        return True

    def check_str(self, container: dict, key: str, path: str, usage: str, allow_empty: bool = True) -> bool:
        if key not in container:
            return False
        value = container[key]
        if not is_str(value):
            self.type_error(path, "字符串", value, usage)
            return False
        if not allow_empty and not value:
            self.add(path, f"应为非空字符串（{usage}）")
            return False
        return True

    def check_int(self, container: dict, key: str, path: str, usage: str, minimum: int | None = None) -> bool:
        if key not in container:
            return False
        value = container[key]
        if not is_int(value):
            self.type_error(path, "整数", value, usage)
            return False
        if minimum is not None and value < minimum:
            self.add(path, f"取值 {value!r} 小于最小允许值 {minimum}（{usage}）")
            return False
        return True

    def check_num(self, container: dict, key: str, path: str, usage: str) -> bool:
        if key not in container:
            return False
        value = container[key]
        if not is_num(value):
            self.type_error(path, "数字", value, usage)
            return False
        return True

    def check_bool(self, container: dict, key: str, path: str, usage: str) -> bool:
        if key not in container:
            return False
        value = container[key]
        if not is_bool(value):
            self.type_error(path, "布尔", value, usage)
            return False
        return True

    def check_regex(self, value, path: str, snippet: str, func: str | None = None, flags: int = 0) -> bool:
        usage = f"引擎 {engine_ref(snippet, func)} 把它交给 re.compile"
        if not is_str(value):
            self.type_error(path, "正则字符串", value, usage)
            return False
        try:
            re.compile(value, flags)
        except re.error as exc:
            self.add(
                path,
                f"正则无法编译：{exc}；引擎 {engine_ref(snippet, func)} 调用 re.compile 时会抛 re.error，规则集加载即失败",
            )
            return False
        return True

    def check_regex_field(self, container: dict, key: str, path: str, snippet: str, func: str | None = None, flags: int = 0) -> bool:
        if key not in container:
            return False
        return self.check_regex(container[key], path, snippet, func, flags)

    # ------------------------------------------------------------ 顶层

    TOP_REQUIRED = {
        "lang": ('data["lang"]', "取规则集语言标识"),
        "actions": ('data["actions"]', "构造合法动作集合"),
        "action_patterns": ('data["action_patterns"]', "编译动作正则表"),
        "value_patterns": ('data["value_patterns"]', "编译数值抽取表"),
        "subject": ('s = data["subject"]', "读取主体抽取配置"),
        "gates": ('self.gates = data["gates"]', "读取门槛配置"),
        "tokenize": ('self.tokenize = data["tokenize"]', "读取分词配置"),
        "dedupe": ('self.dedupe = data["dedupe"]', "读取去重配置"),
        "reject_codes": ('self.reject_codes = data["reject_codes"]', "读取拒绝码表"),
    }

    def validate(self) -> list[tuple[str, str]]:
        d = self.data
        if not isinstance(d, dict):
            self.add("$", f"规则集顶层应为对象，实际是{type_name(d)}")
            return self.errors

        for key, (snippet, purpose) in self.TOP_REQUIRED.items():
            if key not in d:
                self.add(
                    key,
                    f"缺少必需键；引擎 {engine_ref(snippet)} {purpose}，缺了加载规则集即抛 "
                    f"KeyError: '{key}'，不会进入判定",
                )

        self._check_meta(d)
        actions = self._check_actions(d)
        self._check_action_patterns(d, actions)
        self._check_value_patterns(d)
        rc_keys, rc_values = self._check_reject_codes(d)
        filter_keys = self._check_filters(d, rc_keys)
        self._check_subject(d)
        self._check_gates(d)
        self._check_tokenize(d)
        self._check_dedupe(d)
        self._check_data_quality(d)
        self._check_r3(d, rc_keys)
        self._check_future_commitment(d, rc_keys, filter_keys)
        self._check_procedural_disclosure(d, rc_keys)
        self._check_proposal_disclosure(d, rc_keys, filter_keys, actions)
        self._check_statistical_release(d, rc_keys)
        self._check_view(d)
        self._check_samples(d, rc_values)
        return self.errors

    def _check_meta(self, d: dict) -> None:
        if "lang" in d:
            self.check_str(d, "lang", "lang", "Ruleset.__init__ 直接读 data['lang']", allow_empty=False)
        for key in ("version", "extract_method"):
            if key in d:
                self.check_str(d, key, key, "Ruleset.__init__ 用 data.get 读取，作为元信息")
        if "default_sources" in d:
            ds = d["default_sources"]
            usage = "main() 通过 rs.default_sources['topic'/'entity'] 取默认源"
            if not isinstance(ds, dict):
                self.type_error("default_sources", "对象", ds, usage)
            else:
                for sub in ("topic", "entity"):
                    if sub in ds:
                        val = ds[sub]
                        if not isinstance(val, list) or not all(is_str(x) for x in val):
                            self.type_error(f"default_sources.{sub}", "字符串数组", val, usage)
        if "source_params" in d and not isinstance(d["source_params"], dict):
            self.type_error(
                "source_params",
                "对象",
                d["source_params"],
                "Ruleset.params 用 source_params.get(source_id) 取单源参数",
            )

    def _check_actions(self, d: dict) -> set[str] | None:
        if "actions" not in d:
            return None
        actions = d["actions"]
        usage = "Ruleset.__init__ 执行 set(data['actions'])；validate_event 用它核对事件动作"
        if not isinstance(actions, list):
            self.type_error("actions", "字符串数组", actions, usage)
            return None
        ok = True
        for i, item in enumerate(actions):
            if not is_str(item) or not item:
                self.type_error(f"actions[{i}]", "非空字符串", item, usage)
                ok = False
        return {x for x in actions if is_str(x)} if ok or True else None

    def _check_action_patterns(self, d: dict, actions: set[str] | None) -> None:
        if "action_patterns" not in d:
            return
        ap = d["action_patterns"]
        if not isinstance(ap, list):
            self.type_error(
                "action_patterns",
                "数组",
                ap,
                f"引擎 {engine_ref(SNIP_ACTION_PATTERNS)} 逐项解包 action, pats",
            )
            return
        for i, entry in enumerate(ap):
            p = f"action_patterns[{i}]"
            if not isinstance(entry, list) or len(entry) != 2:
                self.add(
                    p,
                    f"应为 [动作名, [正则...]] 两元素数组，实际是 {entry!r}；引擎 "
                    f"{engine_ref(SNIP_ACTION_PATTERNS)} 解包会抛 ValueError",
                )
                continue
            action, pats = entry
            if not is_str(action) or not action:
                self.type_error(f"{p}[0]", "动作名字符串", action, "引擎把它作为动作名写入检测结果")
            elif actions is not None and action not in actions:
                self.add(
                    f"{p}[0]",
                    f"动作名 {action!r} 不在 actions 列表中；detect_action 产出它后，validate_event 会判 unparsed_action（{engine_ref(SNIP_ACTION_NOT_IN_ACTIONS, 'validate_event')}）",
                )
            if not isinstance(pats, list):
                self.type_error(
                    f"{p}[1]",
                    "正则字符串数组",
                    pats,
                    f"引擎 {engine_ref('for p in pats', 'Ruleset')} 逐个 re.compile(p, re.I)",
                )
                continue
            for j, pat in enumerate(pats):
                self.check_regex(pat, f"{p}[1][{j}]", "for p in pats", "Ruleset", flags=re.I)

    def _check_value_patterns(self, d: dict) -> None:
        if "value_patterns" not in d:
            return
        vp = d["value_patterns"]
        if not isinstance(vp, list):
            self.type_error(
                "value_patterns",
                "数组",
                vp,
                f"引擎 {engine_ref(SNIP_VALUE_PATTERNS)} 逐项编译",
            )
            return
        for i, item in enumerate(vp):
            p = f"value_patterns[{i}]"
            if not isinstance(item, dict):
                self.type_error(p, "对象", item, f"引擎 {engine_ref(SNIP_VALUE_PATTERNS)} 按下标读 kind/pattern")
                continue
            if not self.require_key(
                item,
                "kind",
                f"{p}.kind",
                f"缺少必需键；引擎 {engine_ref(SNIP_VALUE_PATTERNS)} 读 p[\"kind\"]，缺了加载即 KeyError",
            ):
                pass
            elif not is_str(item["kind"]) or not item["kind"]:
                self.type_error(f"{p}.kind", "非空字符串", item["kind"], "作为 detect_value 返回的数值种类名")
            if not self.require_key(
                item,
                "pattern",
                f"{p}.pattern",
                f"缺少必需键；引擎 {engine_ref(SNIP_VALUE_PATTERNS)} 读 p[\"pattern\"] 并 re.compile，缺了加载即 KeyError",
            ):
                pass
            else:
                self.check_regex(item["pattern"], f"{p}.pattern", 're.compile(p["pattern"], re.I)', flags=re.I)
            if "number_group" in item:
                self.check_int(item, "number_group", f"{p}.number_group", "detect_value 用 m.group(number_group) 取数字", minimum=1)
            if "unit" in item:
                if not is_str(item["unit"]):
                    self.type_error(f"{p}.unit", "字符串", item["unit"], "detect_value 返回的 unit 字段")
                elif item["unit"] == "lower":
                    if not self.require_key(
                        item,
                        "unit_group",
                        f"{p}.unit_group",
                        f"unit='lower' 时必须给 unit_group；detect_value 在 {engine_ref(SNIP_UNIT_GROUP)} 直接读 cfg[\"unit_group\"]，缺了会抛 KeyError",
                    ):
                        pass
                    else:
                        self.check_int(item, "unit_group", f"{p}.unit_group", "detect_value 用 m.group(unit_group) 取单位", minimum=1)
                elif item["unit"] == "percent" or item["unit"] == "phase":
                    pass

    def _check_reject_codes(self, d: dict) -> tuple[set[str] | None, set[str] | None]:
        if "reject_codes" not in d:
            return None, None
        rc = d["reject_codes"]
        usage = "Ruleset.code(key) 执行 self.reject_codes[key]"
        if not isinstance(rc, dict):
            self.type_error("reject_codes", "对象", rc, usage)
            return None, None
        for key, value in rc.items():
            if not is_str(key) or not key:
                self.type_error(f"reject_codes.{key}", "非空字符串键", key, usage)
            if not is_str(value):
                self.type_error(f"reject_codes.{key}", "字符串", value, f"{usage} 返回它作为拒绝原因")
        base_codes = [
            "missing_time",
            "out_of_window",
            "missing_url",
            "missing_excerpt",
            "subject_not_in_text",
            "unparsed_action",
            "unparsed_subject",
        ]
        for code in base_codes:
            if code not in rc:
                snippet = f'rs.code("{code}")'
                self.add(
                    f"reject_codes.{code}",
                    f"缺少引擎内置拒绝码键 {code}；build_event/validate_event 在 {engine_ref(snippet)} 直接调用 rs.code(\"{code}\")，缺了会在判定途中抛 KeyError",
                )
        keys = {k for k in rc if is_str(k)}
        values = {v for v in rc.values() if is_str(v)}
        return keys, values

    def _check_ref_code(self, value, path: str, rc_keys: set[str] | None, usage: str) -> None:
        if not is_str(value):
            return
        if rc_keys is not None and value not in rc_keys:
            self.add(
                path,
                f"引用的拒绝码 {value!r} 不在 reject_codes 的键中；{usage}，缺了会在判定途中抛 KeyError",
            )

    def _check_filters(self, d: dict, rc_keys: set[str] | None) -> set[str] | None:
        filter_keys: set[str] | None = None
        if "filters" in d:
            fl = d["filters"]
            if not isinstance(fl, list):
                self.type_error(
                    "filters",
                    "数组",
                    fl,
                    f"引擎 {engine_ref(SNIP_FILTERS)} 逐项编译过滤器",
                )
                return None
            filter_keys = set()
            for i, item in enumerate(fl):
                p = f"filters[{i}]"
                if not isinstance(item, dict):
                    self.type_error(
                        p,
                        "对象",
                        item,
                        f"引擎 {engine_ref(SNIP_FILTERS)} 按下标读 key/pattern",
                    )
                    continue
                if not self.require_key(
                    item,
                    "key",
                    f"{p}.key",
                    f"缺少必需键；引擎 {engine_ref(SNIP_FILTER_KEY)} 读 f[\"key\"]，缺了加载即 KeyError",
                ):
                    pass
                else:
                    if not is_str(item["key"]) or not item["key"]:
                        self.type_error(f"{p}.key", "非空字符串", item["key"], "apply_filters 返回它并传给 rs.code(key)")
                    else:
                        filter_keys.add(item["key"])
                        self._check_ref_code(
                            item["key"],
                            f"{p}.key",
                            rc_keys,
                            f"apply_filters 命中后返回该键并调用 {engine_ref('return self.reject_codes[key]', 'code')} 查表",
                        )
                if not self.require_key(
                    item,
                    "pattern",
                    f"{p}.pattern",
                    f"缺少必需键；引擎 {engine_ref(SNIP_FILTER_PATTERN)} 直接读 f[\"pattern\"] 并 re.compile，缺了加载即 KeyError",
                ):
                    pass
                else:
                    self.check_regex(
                        item["pattern"],
                        f"{p}.pattern",
                        '"pattern": re.compile(f["pattern"], re.I)',
                        flags=re.I,
                    )
                if "stage" in item:
                    if not is_str(item["stage"]) or item["stage"] not in ("title", "text", "subject"):
                        self.add(
                            f"{p}.stage",
                            f"应为 'title' / 'text' / 'subject' 之一，实际是 {item['stage']!r}；apply_filters 只按这三个阶段匹配，写错会让该过滤器永不触发",
                        )
                if "where" in item:
                    if not is_str(item["where"]) or item["where"] not in ("contains", "title_prefix", "title_suffix"):
                        self.add(
                            f"{p}.where",
                            f"应为 'contains' / 'title_prefix' / 'title_suffix' 之一，实际是 {item['where']!r}；filter_hit 只对 title_prefix 做 match，其余走 search",
                        )
                if "unless_patterns" in item and item["unless_patterns"] is not None:
                    ups = item["unless_patterns"]
                    if not isinstance(ups, list):
                        self.type_error(f"{p}.unless_patterns", "正则字符串数组", ups, "Ruleset.__init__ 逐项 re.compile(p, re.I)")
                    else:
                        for j, up in enumerate(ups):
                            self.check_regex(
                                up,
                                f"{p}.unless_patterns[{j}]",
                                'for p in f.get("unless_patterns") or []',
                                flags=re.I,
                            )
        return filter_keys

    def _check_subject(self, d: dict) -> None:
        if "subject" not in d:
            return
        s = d["subject"]
        if not isinstance(s, dict):
            self.type_error("subject", "对象", s, f"引擎 {engine_ref(SNIP_SUBJECT)} 按下标读取主体抽取参数")
            return
        if "anchor_prefix" in s:
            self.check_bool(s, "anchor_prefix", "subject.anchor_prefix", "extract_subject 用它决定中文前缀模式")
        if "anchor_skip" in s and s["anchor_skip"] is not None:
            arr = s["anchor_skip"]
            if not isinstance(arr, list):
                self.type_error("subject.anchor_skip", "正则字符串数组", arr, "Ruleset.__init__ 逐项 re.compile")
            else:
                for i, pat in enumerate(arr):
                    self.check_regex(pat, f"subject.anchor_skip[{i}]", 'for p in s.get("anchor_skip") or []')
        for key, snippet in (
            ("split", '"split_re": re.compile(s["split"])'),
            ("cut", 're.compile(s["cut"], re.I)'),
            ("leading_clause", 're.compile(s["leading_clause"], re.I)'),
            ("trailing_strip", 're.compile(s["trailing_strip"], re.I)'),
            ("article_strip", 're.compile(s["article_strip"], re.I)'),
        ):
            if key in s and s[key] is not None:
                flags = 0 if key == "split" else re.I
                self.check_regex(s[key], f"subject.{key}", snippet, flags=flags)
        if "strip_chars" in s and not is_str(s["strip_chars"]):
            self.type_error("subject.strip_chars", "字符串", s["strip_chars"], "extract_subject 直接调用 prefix.strip(strip_chars)")

    def _check_gates(self, d: dict) -> None:
        if "gates" not in d:
            return
        g = d["gates"]
        if not isinstance(g, dict):
            self.type_error("gates", "对象", g, f"引擎 {engine_ref(SNIP_GATES)} 按下标读取门槛")
            return
        int_fields = [
            ("excerpt_min", 'rs.gates["excerpt_min"]', "build_event/validate_event 用它过滤过短的摘要"),
            ("excerpt_kind_min", 'rs.gates["excerpt_kind_min"]', "build_event 用它判定 excerpt_kind 是 summary 还是 headline"),
            ("subject_min_len", 'g["subject_min_len"]', "extract_subject 用它限制主体最短长度"),
            ("subject_max_len", 'g["subject_max_len"]', "extract_subject/future_commitment_candidate 用它限制主体最长长度"),
            ("subject_min_class_chars", 'g["subject_min_class_chars"]', "extract_subject 用它要求主体最少有效字符数"),
        ]
        for key, snippet, usage in int_fields:
            if not self.require_key(
                g,
                key,
                f"gates.{key}",
                f"缺少必需键；引擎 {engine_ref(snippet)} 直接用 g[\"{key}\"]，缺了在判定途中抛 KeyError",
            ):
                continue
            self.check_int(g, key, f"gates.{key}", usage)
        if not self.require_key(
            g,
            "subject_first_char",
            "gates.subject_first_char",
            f"缺少必需键；引擎 {engine_ref(SNIP_SUBJECT_FIRST_CHAR)} 直接读 g[\"subject_first_char\"]，缺了在 extract_subject 抛 KeyError",
        ):
            pass
        else:
            self.check_regex(g["subject_first_char"], "gates.subject_first_char", 're.match(g["subject_first_char"], cand)', "extract_subject")
        if "subject_lead_code" in g and g["subject_lead_code"] not in (None, ""):
            self.check_regex(g["subject_lead_code"], "gates.subject_lead_code", 're.match(lead, cand)', "extract_subject")
        for key in ("require_subject_in_text", "require_action_anchor"):
            if key in g:
                self.check_bool(g, key, f"gates.{key}", "规则集门槛开关（布尔）")

    def _check_tokenize(self, d: dict) -> None:
        if "tokenize" not in d:
            return
        t = d["tokenize"]
        if not isinstance(t, dict):
            self.type_error("tokenize", "对象", t, f"引擎 {engine_ref(SNIP_TOKENIZE)} 按下标读取分词配置")
            return
        if not self.require_key(
            t,
            "pattern",
            "tokenize.pattern",
            f"缺少必需键；引擎 {engine_ref(SNIP_TOKENIZE_PATTERN, 'norm_tokens')} 直接读 tokenize[\"pattern\"]，缺了去重时抛 KeyError",
        ):
            pass
        else:
            self.check_regex(t["pattern"], "tokenize.pattern", 'words = re.findall(rs.tokenize["pattern"], title.lower())', "norm_tokens")
        if "min_len" in t:
            self.check_int(t, "min_len", "tokenize.min_len", "norm_tokens 用 len(w) >= min_len 过滤词", minimum=0)
        if "stopwords" in t and t["stopwords"] is not None:
            arr = t["stopwords"]
            if not isinstance(arr, list) or not all(is_str(x) for x in arr):
                self.type_error("tokenize.stopwords", "字符串数组", arr, "norm_tokens 用 set(stopwords) 过滤停用词")

    def _check_dedupe(self, d: dict) -> None:
        if "dedupe" not in d:
            return
        cfg = d["dedupe"]
        if not isinstance(cfg, dict):
            self.type_error("dedupe", "对象", cfg, f"引擎 {engine_ref(SNIP_DEDUPE)} 按下标读取去重配置")
            return
        if not self.require_key(
            cfg,
            "merge_sources",
            "dedupe.merge_sources",
            f"缺少必需键；引擎 {engine_ref(SNIP_MERGE_SOURCES, 'same_event')} 直接读 merge_sources，缺了去重时抛 KeyError",
        ):
            pass
        elif not isinstance(cfg["merge_sources"], list) or not all(is_str(x) for x in cfg["merge_sources"]):
            self.type_error("dedupe.merge_sources", "字符串数组", cfg["merge_sources"], "same_event 用它判断哪些源之间允许合并")
        if not self.require_key(
            cfg,
            "day_tolerance",
            "dedupe.day_tolerance",
            f"缺少必需键；引擎 {engine_ref(SNIP_DAY_TOLERANCE, 'same_event')} 直接读 day_tolerance，缺了去重时抛 KeyError",
        ):
            pass
        else:
            self.check_num(cfg, "day_tolerance", "dedupe.day_tolerance", "same_event 用它限制两事件最多相差几天")
        if not self.require_key(
            cfg,
            "jaccard_min",
            "dedupe.jaccard_min",
            f"缺少必需键；引擎 {engine_ref(SNIP_JACCARD_MIN, 'same_event')} 直接读 jaccard_min，缺了去重时抛 KeyError",
        ):
            pass
        else:
            self.check_num(cfg, "jaccard_min", "dedupe.jaccard_min", "same_event 用它与 Jaccard 相似度比较")

    def _check_data_quality(self, d: dict) -> None:
        if "data_quality" not in d:
            return
        dq = d["data_quality"]
        if not isinstance(dq, dict):
            self.type_error("data_quality", "对象", dq, "compute_data_quality 用 .get 读取 by_url_kind/default")
            return
        if "by_url_kind" in dq:
            if not isinstance(dq["by_url_kind"], dict) or not all(
                is_str(k) and is_str(v) for k, v in dq["by_url_kind"].items()
            ):
                self.type_error("data_quality.by_url_kind", "字符串到字符串的对象", dq["by_url_kind"], "compute_data_quality 按 url_kind 查这张表")
        if "default" in dq and not is_str(dq["default"]):
            self.type_error("data_quality.default", "字符串", dq["default"], "compute_data_quality 查不到 url_kind 时回退它")

    def _check_r3(self, d: dict, rc_keys: set[str] | None) -> None:
        if "r3" not in d or d["r3"] is None:
            return
        cfg = d["r3"]
        if not isinstance(cfg, dict):
            self.type_error("r3", "对象", cfg, f"引擎 {engine_ref(SNIP_R3)} 按下标读取 R3 配置")
            return
        for key, snippet, usage in (
            ("missing_publisher_code", 'r3["missing_publisher_code"]', "r3_check 在缺发布主体时返回它，再交给 rs.code() 查表"),
            ("missing_scope_code", 'r3["missing_scope_code"]', "r3_check 在缺时段/单位或统计范围时返回它，再交给 rs.code() 查表"),
        ):
            if not self.require_key(
                cfg,
                key,
                f"r3.{key}",
                f"缺少必需键；引擎 {engine_ref(snippet)} 直接读 r3[\"{key}\"]，缺了加载即 KeyError",
            ):
                continue
            if not is_str(cfg[key]):
                self.type_error(f"r3.{key}", "字符串", cfg[key], usage)
            else:
                self._check_ref_code(cfg[key], f"r3.{key}", rc_keys, usage)
        for key, snippet in (
            ("collective_pattern", 're.compile(r3["collective_pattern"])'),
            ("publisher_pattern", 're.compile(r3["publisher_pattern"])'),
            ("time_or_unit_pattern", 're.compile(r3["time_or_unit_pattern"])'),
            ("scope_pattern", 're.compile(r3["scope_pattern"])'),
        ):
            if key in cfg and cfg[key] is not None:
                self.check_regex(cfg[key], f"r3.{key}", snippet)

    def _check_future_commitment(self, d: dict, rc_keys: set[str] | None, filter_keys: set[str] | None) -> None:
        if "future_commitment" not in d or d["future_commitment"] is None:
            return
        cfg = d["future_commitment"]
        if not isinstance(cfg, dict):
            self.type_error("future_commitment", "对象", cfg, f"引擎 {engine_ref(SNIP_FC)} 按下标读取未来承诺配置")
            return
        if not self.require_key(
            cfg,
            "reject_code",
            "future_commitment.reject_code",
            f"缺少必需键；引擎 {engine_ref(SNIP_FC_REJECT_CODE)} 直接读 fc[\"reject_code\"]，缺了加载即 KeyError",
        ):
            pass
        elif not is_str(cfg["reject_code"]):
            self.type_error("future_commitment.reject_code", "字符串", cfg["reject_code"], "build_event 用 rs.code(future_commitment['reject_code']) 返回拒绝原因")
        else:
            self._check_ref_code(
                cfg["reject_code"],
                "future_commitment.reject_code",
                rc_keys,
                f"build_event 在 {engine_ref(SNIP_RS_FC_REJECT_CODE)} 把它传给 rs.code()",
            )
        if not self.require_key(
            cfg,
            "skip_key",
            "future_commitment.skip_key",
            f"缺少必需键；引擎 {engine_ref(SNIP_FC_SKIP_KEY)} 直接读 fc[\"skip_key\"]，缺了加载即 KeyError",
        ):
            pass
        elif not is_str(cfg["skip_key"]):
            self.type_error("future_commitment.skip_key", "字符串", cfg["skip_key"], "build_event 把它加入 skip 集合跳过同名过滤器")
        elif filter_keys is not None and cfg["skip_key"] not in filter_keys:
            self.add(
                "future_commitment.skip_key",
                f"skip_key {cfg['skip_key']!r} 不在 filters[].key 中；build_event 的 skip 集合不会跳过任何过滤器，未来承诺条目会被误过滤",
            )
        enabled = "marker_pattern" in cfg and bool(cfg.get("marker_pattern"))
        for key, snippet in (
            ("marker_pattern", 're.compile(fc["marker_pattern"])'),
            ("collective_pattern", 're.compile(fc["collective_pattern"])'),
            ("question_pattern", 're.compile(fc["question_pattern"])'),
            ("schedule_pattern", 're.compile(fc["schedule_pattern"])'),
            ("head_split_pattern", 're.compile(fc["head_split_pattern"])'),
        ):
            if key in cfg and cfg[key] is not None:
                self.check_regex(cfg[key], f"future_commitment.{key}", snippet)
        if enabled:
            if not self.require_key(
                cfg,
                "head_split_pattern",
                "future_commitment.head_split_pattern",
                f"配了 marker_pattern 就启用本段；future_commitment_candidate 在 {engine_ref(SNIP_FC_HEAD_SPLIT, 'future_commitment_candidate')} 对 head_split 调 .split，缺了抛 AttributeError: 'NoneType' object has no attribute 'split'",
            ):
                pass
            if not self.require_key(
                cfg,
                "head_min_len",
                "future_commitment.head_min_len",
                f"配了 marker_pattern 就启用本段；future_commitment_candidate 在 {engine_ref(SNIP_HEAD_MIN_LEN, 'future_commitment_candidate')} 拿它与主体长度比大小，缺了抛 TypeError",
            ):
                pass
            else:
                self.check_int(
                    cfg,
                    "head_min_len",
                    "future_commitment.head_min_len",
                    "future_commitment_candidate 用它限制标题头部最短长度",
                    minimum=0,
                )

    def _check_procedural_disclosure(self, d: dict, rc_keys: set[str] | None) -> None:
        if "procedural_disclosure" not in d or d["procedural_disclosure"] is None:
            return
        cfg = d["procedural_disclosure"]
        if not isinstance(cfg, dict):
            self.type_error("procedural_disclosure", "对象", cfg, f"引擎 {engine_ref(SNIP_PD)} 按下标读取程序性披露配置")
            return
        if not self.require_key(
            cfg,
            "reject_code",
            "procedural_disclosure.reject_code",
            f"缺少必需键；引擎 {engine_ref(SNIP_PD_REJECT_CODE)} 直接读 pd[\"reject_code\"]，缺了加载即 KeyError",
        ):
            pass
        elif not is_str(cfg["reject_code"]):
            self.type_error("procedural_disclosure.reject_code", "字符串", cfg["reject_code"], "build_event 用 rs.code(procedural_disclosure['reject_code']) 返回拒绝原因")
        else:
            self._check_ref_code(
                cfg["reject_code"],
                "procedural_disclosure.reject_code",
                rc_keys,
                f"build_event 在 {engine_ref(SNIP_RS_PD_REJECT_CODE)} 把它传给 rs.code()",
            )
        for key, snippet in (
            ("doc_form_pattern", 're.compile(pd["doc_form_pattern"])'),
            ("decision_pattern", 're.compile(pd["decision_pattern"])'),
            ("completed_state_pattern", 're.compile(pd["completed_state_pattern"])'),
            ("non_substantive_pattern", 're.compile(pd["non_substantive_pattern"])'),
            ("result_evidence_pattern", 're.compile(pd["result_evidence_pattern"])'),
            ("matter_pattern", 're.compile(pd["matter_pattern"])'),
        ):
            if key in cfg and cfg[key] is not None:
                self.check_regex(cfg[key], f"procedural_disclosure.{key}", snippet)
        if "_open_set" in cfg:
            self.check_bool(cfg, "_open_set", "procedural_disclosure._open_set", "开放集标记（文档用）")
        if "_fallback" in cfg:
            self.check_str(cfg, "_fallback", "procedural_disclosure._fallback", "回退说明（文档用）")

    def _check_proposal_disclosure(
        self, d: dict, rc_keys: set[str] | None, filter_keys: set[str] | None, actions: set[str] | None
    ) -> None:
        if "proposal_disclosure" not in d or d["proposal_disclosure"] is None:
            return
        cfg = d["proposal_disclosure"]
        if not isinstance(cfg, dict):
            self.type_error("proposal_disclosure", "对象", cfg, f"引擎 {engine_ref(SNIP_PP)} 按下标读取拟议披露配置")
            return
        if not self.require_key(
            cfg,
            "action",
            "proposal_disclosure.action",
            f"缺少必需键；引擎 {engine_ref(SNIP_PP_ACTION)} 直接读 pp[\"action\"]，缺了加载即 KeyError",
        ):
            pass
        elif not is_str(cfg["action"]) or not cfg["action"]:
            self.type_error("proposal_disclosure.action", "非空字符串", cfg["action"], "proposal_candidate 命中时把它作为事件动作写入")
        if not self.require_key(
            cfg,
            "skip_key",
            "proposal_disclosure.skip_key",
            f"缺少必需键；引擎 {engine_ref(SNIP_PP_SKIP_KEY)} 直接读 pp[\"skip_key\"]，缺了加载即 KeyError",
        ):
            pass
        elif not is_str(cfg["skip_key"]):
            self.type_error("proposal_disclosure.skip_key", "字符串", cfg["skip_key"], "build_event 把它加入 skip 集合跳过同名过滤器")
        elif filter_keys is not None and cfg["skip_key"] not in filter_keys:
            self.add(
                "proposal_disclosure.skip_key",
                f"skip_key {cfg['skip_key']!r} 不在 filters[].key 中；build_event 的 skip 集合不会跳过任何过滤器，拟议条目会被误过滤",
            )
        enabled = "marker_pattern" in cfg and bool(cfg.get("marker_pattern"))
        for key, snippet in (
            ("marker_pattern", 're.compile(pp["marker_pattern"])'),
            ("collective_pattern", 're.compile(pp["collective_pattern"])'),
            ("question_pattern", 're.compile(pp["question_pattern"])'),
            ("schedule_pattern", 're.compile(pp["schedule_pattern"])'),
            ("matter_pattern", 're.compile(pp["matter_pattern"])'),
            ("head_split_pattern", 're.compile(pp["head_split_pattern"])'),
            ("head_prefix_split_pattern", 're.compile(pp["head_prefix_split_pattern"])'),
            ("tail_char_pattern", 're.compile(pp["tail_char_pattern"])'),
        ):
            if key in cfg and cfg[key] is not None:
                self.check_regex(cfg[key], f"proposal_disclosure.{key}", snippet)
        if enabled:
            if not self.require_key(
                cfg,
                "head_prefix_split_pattern",
                "proposal_disclosure.head_prefix_split_pattern",
                f"配了 marker_pattern 就启用本段；proposal_candidate 在 {engine_ref(SNIP_PP_HEAD_PREFIX_SPLIT, 'proposal_candidate')} 对 head_prefix_split 调 .split，缺了抛 AttributeError: 'NoneType' object has no attribute 'split'",
            ):
                pass
            if not self.require_key(
                cfg,
                "head_split_pattern",
                "proposal_disclosure.head_split_pattern",
                f"配了 marker_pattern 就启用本段；proposal_candidate 在 {engine_ref(SNIP_PP_HEAD_SPLIT, 'proposal_candidate')} 对 head_split 调 .split，缺了抛 AttributeError: 'NoneType' object has no attribute 'split'",
            ):
                pass
            if not self.require_key(
                cfg,
                "head_min_len",
                "proposal_disclosure.head_min_len",
                f"配了 marker_pattern 就启用本段；proposal_candidate 在 {engine_ref(SNIP_HEAD_MIN_LEN, 'proposal_candidate')} 拿它与主体长度比大小，缺了抛 TypeError",
            ):
                pass
            else:
                self.check_int(
                    cfg,
                    "head_min_len",
                    "proposal_disclosure.head_min_len",
                    "proposal_candidate 用它限制标题头部最短长度",
                    minimum=0,
                )
            if not self.require_key(
                cfg,
                "tail_char_pattern",
                "proposal_disclosure.tail_char_pattern",
                f"配了 marker_pattern 就启用本段；proposal_candidate 在 {engine_ref(SNIP_TAIL_CHAR_PATTERN, 'proposal_candidate')} 对 tail_char_pattern 调 .findall，缺了抛 AttributeError: 'NoneType' object has no attribute 'findall'",
            ):
                pass
            if not self.require_key(
                cfg,
                "tail_min_chars",
                "proposal_disclosure.tail_min_chars",
                f"配了 marker_pattern 就启用本段；proposal_candidate 在 {engine_ref(SNIP_TAIL_CHAR_PATTERN, 'proposal_candidate')} 拿 tail_min_chars 与匹配数比大小，缺了抛 TypeError",
            ):
                pass
            else:
                self.check_int(
                    cfg,
                    "tail_min_chars",
                    "proposal_disclosure.tail_min_chars",
                    "proposal_candidate 用它要求标记后最少字符数",
                    minimum=0,
                )
            if is_str(cfg.get("action")) and actions is not None and cfg["action"] not in actions:
                self.add(
                    "proposal_disclosure.action",
                    f"动作名 {cfg['action']!r} 不在 actions 列表中；proposal_candidate 产出它后，validate_event 会判 unparsed_action（{engine_ref(SNIP_ACTION_NOT_IN_ACTIONS, 'validate_event')}）",
                )

    def _check_statistical_release(self, d: dict, rc_keys: set[str] | None) -> None:
        if "statistical_release" not in d or d["statistical_release"] is None:
            return
        cfg = d["statistical_release"]
        if not isinstance(cfg, dict):
            self.type_error("statistical_release", "对象", cfg, f"引擎 {engine_ref(SNIP_ST)} 按下标读取统计发布配置")
            return
        if not self.require_key(
            cfg,
            "reject_code",
            "statistical_release.reject_code",
            f"缺少必需键；引擎 {engine_ref(SNIP_ST_REJECT_CODE)} 直接读 st[\"reject_code\"]，缺了加载即 KeyError",
        ):
            pass
        elif not is_str(cfg["reject_code"]):
            self.type_error("statistical_release.reject_code", "字符串", cfg["reject_code"], "build_event 用 rs.code(statistical_release['reject_code']) 返回拒绝原因")
        else:
            self._check_ref_code(
                cfg["reject_code"],
                "statistical_release.reject_code",
                rc_keys,
                f"build_event 在 {engine_ref(SNIP_RS_ST_REJECT_CODE)} 把它传给 rs.code()",
            )
        for key, snippet in (
            ("publisher_pattern", 're.compile(st["publisher_pattern"])'),
            ("data_pattern", 're.compile(st["data_pattern"])'),
            ("decision_pattern", 're.compile(st["decision_pattern"])'),
        ):
            if key in cfg and cfg[key] is not None:
                self.check_regex(cfg[key], f"statistical_release.{key}", snippet)

    def _check_view(self, d: dict) -> None:
        if "view" not in d or d["view"] is None:
            return
        cfg = d["view"]
        if not isinstance(cfg, dict):
            self.type_error("view", "对象", cfg, f"引擎 {engine_ref(SNIP_VIEW)} 按下标读取视图层配置")
            return
        if not cfg:
            return
        required_regex = (
            ("named_actor_forbidden", 're.compile(view["named_actor_forbidden"])'),
            ("after_strip_prefix", 're.compile(view["after_strip_prefix"])'),
            ("after_core_strip", 're.compile(view["after_core_strip"])'),
            ("genre_suffix", 're.compile(view["genre_suffix"])'),
            ("object_char_pattern", 're.compile(view["object_char_pattern"])'),
        )
        for key, snippet in required_regex:
            if not self.require_key(
                cfg,
                key,
                f"view.{key}",
                f"缺少必需键；view 段一旦出现，引擎 {engine_ref(snippet)} 直接 re.compile(view[\"{key}\"])，缺了加载即 KeyError",
            ):
                continue
            self.check_regex(cfg[key], f"view.{key}", snippet)
        if not self.require_key(
            cfg,
            "labels",
            "view.labels",
            f"缺少必需键；引擎 {engine_ref(SNIP_VIEW_LABELS)} 直接读 view[\"labels\"]，缺了加载即 KeyError",
        ):
            pass
        elif not isinstance(cfg["labels"], dict):
            self.type_error("view.labels", "对象", cfg["labels"], "compute_view 读 cfg['labels']['yes'/'no'/'unknown']")
        else:
            labels = cfg["labels"]
            for key in ("yes", "no", "unknown"):
                if not self.require_key(
                    labels,
                    key,
                    f"view.labels.{key}",
                    f"缺少必需键；compute_view 在 {engine_ref(SNIP_CFG_LABELS_YES)} 附近直接读 labels[\"{key}\"]，缺了判定时抛 KeyError",
                ):
                    continue
                if not is_str(labels[key]):
                    self.type_error(f"view.labels.{key}", "字符串", labels[key], "compute_view 把它写入 view.self_contained/increment")
        if "quote_pairs" in cfg:
            qp = cfg["quote_pairs"]
            if not isinstance(qp, list):
                self.type_error("view.quote_pairs", "二元组数组", qp, f"引擎 {engine_ref(SNIP_QUOTE_PAIRS)} 逐项转 tuple")
            else:
                for i, pair in enumerate(qp):
                    if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not all(is_str(x) for x in pair):
                        self.add(
                            f"view.quote_pairs[{i}]",
                            f"应为两个字符串组成的数组，实际是 {pair!r}；strip_quoted 在 for o, c in pairs 解包时抛 ValueError",
                        )
        for key, snippet in (
            ("main_clause_split", 're.compile(view["main_clause_split"])'),
            ("generic_actor", 're.compile(view["generic_actor"])'),
            ("object_evidence", 're.compile(view["object_evidence"])'),
        ):
            if key in cfg and cfg[key] not in (None, ""):
                self.check_regex(cfg[key], f"view.{key}", snippet)
        if "object_fallback_min_chars" in cfg:
            self.check_int(
                cfg,
                "object_fallback_min_chars",
                "view.object_fallback_min_chars",
                f"compute_view 在 {engine_ref(SNIP_OBJECT_FALLBACK, 'compute_view')} 用它判定对象是否可指认",
                minimum=0,
            )
        if "exclusions" in cfg:
            ex = cfg["exclusions"]
            if not isinstance(ex, list):
                self.type_error("view.exclusions", "对象数组", ex, f"引擎 {engine_ref(SNIP_EXCLUSIONS)} 逐项读 key/pattern")
            else:
                for i, item in enumerate(ex):
                    p = f"view.exclusions[{i}]"
                    if not isinstance(item, dict):
                        self.type_error(p, "对象", item, "Ruleset.__init__ 按下标读 key/pattern")
                        continue
                    if not self.require_key(
                        item,
                        "key",
                        f"{p}.key",
                        f"缺少必需键；引擎 {engine_ref(SNIP_X_KEY_PATTERN)} 直接读 x[\"key\"]，缺了加载即 KeyError",
                    ):
                        pass
                    elif not is_str(item["key"]) or not item["key"]:
                        self.type_error(f"{p}.key", "非空字符串", item["key"], "compute_view 把它作为 view.reason 返回")
                    if not self.require_key(
                        item,
                        "pattern",
                        f"{p}.pattern",
                        f"缺少必需键；引擎 {engine_ref(SNIP_X_KEY_PATTERN)} 直接 re.compile(x[\"pattern\"])，缺了加载即 KeyError",
                    ):
                        pass
                    else:
                        self.check_regex(
                            item["pattern"],
                            f"{p}.pattern",
                            '(x["key"], re.compile(x["pattern"], re.I))',
                            flags=re.I,
                        )

    def _check_samples(self, d: dict, rc_values: set[str] | None) -> None:
        if "samples" not in d or d["samples"] is None:
            return
        cfg = d["samples"]
        if not isinstance(cfg, dict):
            self.type_error("samples", "对象", cfg, "check_ruleset_samples 读 samples.positive / samples.negative")
            return
        expect_keys = {"is_event", "code", "action", "subject"}
        for kind in ("positive", "negative"):
            if not self.require_key(
                cfg,
                kind,
                f"samples.{kind}",
                f"samples 段一旦出现必须同时给 positive 与 negative 两个数组；tests/check_ruleset_samples.py 逐条执行它们，缺了正反例校验无从跑起",
            ):
                continue
            arr = cfg[kind]
            if not isinstance(arr, list):
                self.type_error(f"samples.{kind}", "数组", arr, "check_ruleset_samples 遍历正反例样本")
                continue
            for i, sample in enumerate(arr):
                p = f"samples.{kind}[{i}]"
                if not isinstance(sample, dict):
                    self.type_error(p, "对象", sample, "check_ruleset_samples 读 sample['text'] 与 sample['expect']")
                    continue
                if not self.require_key(
                    sample,
                    "text",
                    f"{p}.text",
                    "缺少必需键；check_ruleset_samples 在 verdict_for_sample 里直接取 sample['text'] 喂给 build_event",
                ):
                    pass
                elif not is_str(sample["text"]) or not sample["text"]:
                    self.type_error(f"{p}.text", "非空字符串", sample["text"], "verdict_for_sample 要求非空 text")
                if not self.require_key(
                    sample,
                    "expect",
                    f"{p}.expect",
                    "缺少必需键；check_ruleset_samples 在 validate_samples 里要求每条样本带非空 expect",
                ):
                    continue
                expect = sample["expect"]
                if not isinstance(expect, dict) or not expect:
                    self.add(f"{p}.expect", f"应为非空对象，实际是 {expect!r}；check_ruleset_samples 要求 expect 非空")
                    continue
                for key, want in expect.items():
                    if key not in expect_keys:
                        self.add(
                            f"{p}.expect.{key}",
                            f"未知期望字段 {key!r}；check_ruleset_samples 只认 {sorted(expect_keys)}，未知字段会被拒绝",
                        )
                        continue
                    if key == "is_event":
                        if not is_bool(want):
                            self.type_error(f"{p}.expect.is_event", "布尔", want, "check_ruleset_samples 比对 is_event")
                    else:
                        if not is_str(want):
                            self.type_error(f"{p}.expect.{key}", "字符串", want, f"check_ruleset_samples 比对 {key}")
                        elif key == "code" and rc_values is not None and want not in rc_values:
                            self.add(
                                f"{p}.expect.code",
                                f"期望拒绝码 {want!r} 不在 reject_codes 的取值中；判定实际返回的是 rs.code() 的值，写错会永远对不上",
                            )


def rel_label(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def validate_file(path: Path) -> tuple[int, int]:
    """返回 (状态码, 错误条数)。0=通过，1=契约失败，2=读取/解析失败。"""
    label = rel_label(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {label} :: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2, 0
    if not isinstance(data, dict):
        print(f"[ERROR] {label} :: 规则集顶层必须是 JSON 对象，实际是{type_name(data)}", file=sys.stderr)
        return 2, 0
    errors = ContractValidator(data, label).validate()
    if errors:
        for path_str, message in errors:
            print(f"[FAIL] {label} :: {path_str} :: {message}")
        print(f"\n{label}: {len(errors)} 处违反规则集契约")
        return 1, len(errors)
    print(f"[OK] {label} 通过规则集契约校验")
    return 0, 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="规则集契约静态校验器（C2）")
    parser.add_argument(
        "--ruleset",
        action="append",
        default=None,
        help="规则集 JSON 路径，可重复；不给则检查 phase0/timeline/rulesets/*.json",
    )
    args = parser.parse_args(argv)
    if args.ruleset:
        paths = [Path(p) for p in args.ruleset]
    else:
        paths = sorted(RULESET_DIR.glob("*.json"))
        if not paths:
            print(f"[ERROR] {rel_label(RULESET_DIR)} 下没有规则集 JSON", file=sys.stderr)
            return 2
    worst = 0
    for path in paths:
        code, _ = validate_file(path)
        if code == 2:
            worst = max(worst, 2)
        elif code == 1 and worst < 2:
            worst = max(worst, 1)
    return worst


if __name__ == "__main__":
    sys.exit(main())
