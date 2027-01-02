# -*- coding: utf-8 -*-
"""判据 / 因子插件通用宿主（共用层：只做加载、调度、IO 与输出格式）。

契约见 contracts/plugin_judge_factor.md。硬约束（AGENTS.md R24）：
- 本文件不写任何判据词表、门槛或拒绝码，也不按语言写分支；
- 判据全部来自插件声明引用的规则集，每条判定读规则集哪一项由 decisions[].reads 声明并在此解析；
- 新增判据/因子插件只新增声明（因子另加实现），本文件与 timeline.py / core.py 不必改动。

T7 增量（共用模块 omninexus/plugin_state.py）：
- 协议字段 protocol 只认 mnx-plugin/1，缺失/不支持统一拒绝 PLUGIN_PROTOCOL_UNSUPPORTED；
- 外置启停表 plugin-state.json 决定启用与否，未记录时读声明 default_enabled；
- 加载前门禁只读声明 JSON（校验 protocol、必填字段、引用文件），不导入任何代码；
- 执行期调用包超时（默认 DEFAULT_CALL_TIMEOUT_S=5.0 秒）与异常捕获，失败只隔离该插件并记拒绝记录。
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TIMELINE_DIR = Path(__file__).resolve().parent
for entry in (str(TIMELINE_DIR), str(ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from omninexus import plugin_state  # noqa: E402
import timeline  # noqa: E402

JUDGE_KEYS = ("protocol", "default_enabled", "schema_version", "kind", "id", "name", "ruleset", "entry", "decisions")
FACTOR_KEYS = (
    "protocol", "default_enabled", "schema_version", "kind", "id", "name",
    "implementation", "function", "inputs", "outputs", "examples",
)
PANEL_KEYS = (
    "protocol", "default_enabled", "schema_version", "kind", "id", "name", "surface",
    "min_w", "min_h", "default_w", "default_h", "content",
)
PANEL_FORBIDDEN = {
    "judgement", "thresholds", "pass_corr", "noise_band", "ruleset", "gate", "gate_rule",
    "width_px", "height_px",
}
FACTOR_ALLOWED_IMPORTS = {
    "__future__", "math", "statistics", "decimal", "fractions", "typing", "numpy", "pandas",
}

PluginContractError = plugin_state.PluginRejected


def _repo_rel_path(rel: str, base: Path = ROOT) -> Path:
    if not isinstance(rel, str) or not rel:
        raise PluginContractError(plugin_state.PLUGIN_CONTRACT_INVALID, "缺少仓库相对路径")
    if rel.startswith(("/", "\\")) or ":" in rel or ".." in Path(rel).parts:
        raise PluginContractError(plugin_state.PLUGIN_CONTRACT_INVALID, "路径必须是仓库相对路径且不含 '..'：" + repr(rel))
    target = (base / rel).resolve()
    try:
        target.relative_to(base.resolve())
    except ValueError as exc:
        raise PluginContractError(plugin_state.PLUGIN_CONTRACT_INVALID, "路径越出仓库：" + repr(rel)) from exc
    return target


def load_plugin(path: str | Path, expected_kind: str | None = None,
                *, state_path: str | Path | None = None) -> tuple[dict, Path]:
    plugin_path = Path(path)
    if not plugin_path.is_absolute():
        plugin_path = (ROOT / plugin_path).resolve()
    spec = plugin_state.read_declaration(plugin_path)
    plugin_state.check_protocol(spec, plugin_path.stem, spec.get("kind"))
    plugin_state.default_enabled_of(spec, plugin_path.stem, spec.get("kind"))
    kind = spec.get("kind")
    if expected_kind and kind != expected_kind:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID,
            "插件 kind 应为 %s，实际 %r" % (expected_kind, kind),
            plugin_path.stem, kind,
        )
    if kind not in {"judge", "factor"}:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID,
            "本宿主只加载 judge / factor 插件，实际 kind=%r" % (kind,),
            plugin_path.stem, kind,
        )
    if spec.get("id") != plugin_path.stem:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID,
            "插件 id=%r 与文件名 stem=%r 不一致" % (spec.get("id"), plugin_path.stem),
            plugin_path.stem, kind,
        )
    if spec.get("schema_version") != 1:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "schema_version 必须为 1", spec.get("id"), kind,
        )
    required = JUDGE_KEYS if kind == "judge" else FACTOR_KEYS
    for key in required:
        if key not in spec:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "插件缺少必填键 " + key, spec.get("id"), kind,
            )
    if kind == "judge" and "lang" in spec:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID,
            "判据插件声明不得带 lang（语言唯一 owner 是规则集）", spec.get("id"), kind,
        )
    if kind == "factor" and "lang" in spec:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID,
            "因子插件声明不得带 lang（因子不按语言分支）", spec.get("id"), kind,
        )
    state = plugin_state.load_state(state_path)
    if not plugin_state.resolve_enabled(spec["id"], spec, state):
        raise PluginContractError(
            plugin_state.PLUGIN_DISABLED,
            "插件在 plugin-state.json 中被禁用：" + spec["id"], spec["id"], kind,
        )
    return spec, plugin_path


def _resolve_parts(node, parts):
    if not parts:
        return [node]
    head, rest = parts[0], parts[1:]
    if head.endswith("[]"):
        key = head[:-2]
        if key:
            if not isinstance(node, dict) or key not in node:
                return None
            node = node[key]
        if not isinstance(node, list) or not node:
            return None
        out = []
        for item in node:
            vals = _resolve_parts(item, rest)
            if vals is None:
                return None
            out.extend(vals)
        return out
    if not isinstance(node, dict) or head not in node:
        return None
    return _resolve_parts(node[head], rest)


def _usable(value) -> bool:
    if value is None:
        return False
    if isinstance(value, (str, list, dict)):
        return len(value) > 0
    return True


def resolve_ruleset_read(ruleset_data: dict, expr: str) -> list:
    if not isinstance(expr, str) or not expr:
        raise PluginContractError(plugin_state.PLUGIN_CONTRACT_INVALID, "reads 路径必须是非空字符串")
    parts = expr.split(".")
    vals = _resolve_parts(ruleset_data, parts)
    if vals is None or not vals:
        raise PluginContractError(plugin_state.PLUGIN_CONTRACT_INVALID, "reads 路径在规则集中解析不到：" + expr)
    for value in vals:
        if not _usable(value):
            raise PluginContractError(plugin_state.PLUGIN_CONTRACT_INVALID, "reads 路径解析到空值：" + expr)
    return vals


def _preview(vals: list):
    value = vals[0] if len(vals) == 1 else vals
    if isinstance(value, (list, dict)):
        return "list[%d]" % len(value) if isinstance(value, list) else "object[%d]" % len(value)
    if isinstance(value, str):
        return value[:60]
    return value


def _gate_entry_file(entry, plugin_id: str) -> None:
    if not isinstance(entry, str) or ":" not in entry:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "entry 必须形如 <仓库相对路径>:<函数名>", plugin_id, "judge",
        )
    module_rel, func_name = entry.rsplit(":", 1)
    module_file = _repo_rel_path(module_rel)
    if not module_file.is_file():
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "entry 文件不存在：" + module_rel, plugin_id, "judge",
        )
    try:
        tree = ast.parse(module_file.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "entry 文件无法解析：%s" % exc, plugin_id, "judge",
        ) from exc
    defined = any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name
        for node in tree.body
    )
    if not defined:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "entry 函数未在文件中定义：" + entry, plugin_id, "judge",
        )


def gate_plugin(path: str | Path, expected_kind: str | None = None,
                *, state_path: str | Path | None = None) -> tuple[dict, Path]:
    """加载前门禁：只读声明 JSON 与引用文件（AST 解析，不导入任何代码）。"""
    spec, plugin_path = load_plugin(path, expected_kind, state_path=state_path)
    kind = spec["kind"]
    plugin_id = spec["id"]
    if kind == "judge":
        ruleset_rel = spec.get("ruleset")
        ruleset_file = _repo_rel_path(ruleset_rel)
        if not ruleset_file.is_file():
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "规则集文件不存在：" + str(ruleset_rel), plugin_id, kind,
            )
        try:
            ruleset_data = json.loads(ruleset_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "规则集读取失败：%s" % exc, plugin_id, kind,
            ) from exc
        if not isinstance(ruleset_data, dict):
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "规则集顶层必须是对象", plugin_id, kind,
            )
        if "lang" not in ruleset_data:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "规则集缺少 lang（语言由规则集 owner）", plugin_id, kind,
            )
        decisions = spec.get("decisions")
        if not isinstance(decisions, list) or not decisions:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "decisions 必须是非空数组", plugin_id, kind,
            )
        seen = set()
        for idx, item in enumerate(decisions):
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item.get("id"):
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID, "decisions[%d] 缺少非空 id" % idx, plugin_id, kind,
                )
            if item["id"] in seen:
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID, "decisions id 重复：" + item["id"], plugin_id, kind,
                )
            seen.add(item["id"])
            reads = item.get("reads")
            if not isinstance(reads, list) or not reads or not all(isinstance(x, str) and x for x in reads):
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID,
                    "decisions[%d].reads 必须是非空字符串数组" % idx, plugin_id, kind,
                )
            for expr in reads:
                try:
                    resolve_ruleset_read(ruleset_data, expr)
                except PluginContractError as exc:
                    raise PluginContractError(
                        plugin_state.PLUGIN_CONTRACT_INVALID, exc.message, plugin_id, kind,
                    ) from exc
        _gate_entry_file(spec.get("entry"), plugin_id)
    else:
        impl_rel = spec.get("implementation")
        impl_file = _repo_rel_path(impl_rel)
        if not impl_file.is_file():
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "因子实现文件不存在：" + str(impl_rel), plugin_id, kind,
            )
        try:
            tree = ast.parse(impl_file.read_text(encoding="utf-8"))
        except (OSError, SyntaxError) as exc:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "因子实现文件无法解析：%s" % exc, plugin_id, kind,
            ) from exc
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] not in FACTOR_ALLOWED_IMPORTS:
                        raise PluginContractError(
                            plugin_state.PLUGIN_CONTRACT_INVALID,
                            "因子实现导入了非纯计算模块：" + alias.name, plugin_id, kind,
                        )
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] not in FACTOR_ALLOWED_IMPORTS:
                    raise PluginContractError(
                        plugin_state.PLUGIN_CONTRACT_INVALID,
                        "因子实现导入了非纯计算模块：" + node.module, plugin_id, kind,
                    )
        func_name = spec.get("function")
        defined = any(
            isinstance(node, ast.FunctionDef) and node.name == func_name
            for node in tree.body
        )
        if not defined:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID,
                "因子实现缺少可调用函数：" + str(func_name), plugin_id, kind,
            )
        for key in ("inputs", "outputs", "examples"):
            value = spec.get(key)
            if not isinstance(value, list) or not value:
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID,
                    "因子声明 %s 必须是非空数组" % key, plugin_id, kind,
                )
    return spec, plugin_path


def _walk_forbidden(value, pointer: str = "$"):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in PANEL_FORBIDDEN:
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID,
                    "面板声明不得携带判定线/门槛/取数键：%s%s" % (pointer, "." + str(key)),
                )
            _walk_forbidden(child, pointer + "." + str(key))
    elif isinstance(value, list):
        for idx, child in enumerate(value):
            _walk_forbidden(child, "%s[%d]" % (pointer, idx))


def gate_panel(path: str | Path, *, state_path: str | Path | None = None) -> tuple[dict, Path]:
    """面板插件门禁：只读声明 JSON，坏面板只被标记失败，不影响数据链与判定产出。"""
    plugin_path = Path(path)
    if not plugin_path.is_absolute():
        plugin_path = (ROOT / plugin_path).resolve()
    spec = plugin_state.read_declaration(plugin_path)
    plugin_state.check_protocol(spec, plugin_path.stem, spec.get("kind"))
    plugin_state.default_enabled_of(spec, plugin_path.stem, spec.get("kind"))
    if spec.get("kind") != "panel":
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "kind 必须为 panel", plugin_path.stem, spec.get("kind"),
        )
    if spec.get("id") != plugin_path.stem:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "面板 id 与文件名 stem 不一致", plugin_path.stem, "panel",
        )
    if spec.get("schema_version") != 1:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "schema_version 必须为 1", spec.get("id"), "panel",
        )
    for key in PANEL_KEYS:
        if key not in spec:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "面板插件缺少必填键 " + key, spec.get("id"), "panel",
            )
    _walk_forbidden(spec)
    content = spec.get("content")
    if not isinstance(content, dict) or content.get("type") not in {"list", "kv", "text"}:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "面板 content 必须是 list / kv / text 对象", spec.get("id"), "panel",
        )
    if content.get("type") == "text":
        if not isinstance(content.get("text"), str) or not content.get("text"):
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "面板 text 类型缺少非空 text", spec.get("id"), "panel",
            )
    else:
        items = content.get("items")
        if not isinstance(items, list) or not items:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "面板 list/kv 类型缺少非空 items", spec.get("id"), "panel",
            )
        allowed = {"label", "value"} if content.get("type") == "list" else {"key", "value"}
        for idx, item in enumerate(items):
            if not isinstance(item, dict) or set(item) != allowed:
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID,
                    "面板 content.items[%d] 只允许键 %s" % (idx, sorted(allowed)), spec.get("id"), "panel",
                )
            for key, val in item.items():
                if not isinstance(val, str) or not val:
                    raise PluginContractError(
                        plugin_state.PLUGIN_CONTRACT_INVALID,
                        "面板 content.items[%d].%s 必须是非空字符串" % (idx, key), spec.get("id"), "panel",
                    )
    state = plugin_state.load_state(state_path)
    if not plugin_state.resolve_enabled(spec["id"], spec, state):
        raise PluginContractError(
            plugin_state.PLUGIN_DISABLED, "面板插件在 plugin-state.json 中被禁用：" + spec["id"],
            spec["id"], "panel",
        )
    return spec, plugin_path


def load_judge_ruleset(plugin_path: str | Path, *, state_path: str | Path | None = None) -> tuple[dict, str, dict, "timeline.Ruleset"]:
    spec, path = gate_plugin(plugin_path, expected_kind="judge", state_path=state_path)
    ruleset_file = _repo_rel_path(spec["ruleset"])
    try:
        ruleset_data = json.loads(ruleset_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "规则集读取失败：%s" % exc, spec.get("id"), "judge",
        ) from exc
    try:
        rs = timeline.Ruleset(ruleset_data)
    except (KeyError, TypeError, ValueError) as exc:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID,
            "规则集无法构造 Ruleset：%s: %s" % (type(exc).__name__, exc), spec.get("id"), "judge",
        ) from exc
    return spec, spec["ruleset"], ruleset_data, rs


def _load_entry(plugin_path: str | Path, *, state_path: str | Path | None = None):
    spec, _ = load_plugin(plugin_path, expected_kind="judge", state_path=state_path)
    entry = spec.get("entry")
    _gate_entry_file(entry, spec.get("id"))
    module_rel, func_name = entry.rsplit(":", 1)
    module_file = _repo_rel_path(module_rel)
    if module_file == (TIMELINE_DIR / "timeline.py").resolve():
        fn = getattr(timeline, func_name, None)
    else:
        mod_spec = importlib.util.spec_from_file_location("mnx_plugin_entry", module_file)
        if mod_spec is None or mod_spec.loader is None:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "无法加载 entry 模块：" + module_rel, spec.get("id"), "judge",
            )
        module = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(module)
        fn = getattr(module, func_name, None)
    if not callable(fn):
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "entry 不可调用：" + str(entry), spec.get("id"), "judge",
        )
    return fn


def judge_provenance(plugin_path: str | Path, *, state_path: str | Path | None = None) -> dict:
    spec, ruleset_rel, ruleset_data, _rs = load_judge_ruleset(plugin_path, state_path=state_path)
    decisions = spec.get("decisions")
    out = []
    for item in decisions:
        resolved = []
        for expr in item["reads"]:
            vals = resolve_ruleset_read(ruleset_data, expr)
            resolved.append({"path": expr, "count": len(vals), "preview": _preview(vals)})
        out.append({"decision": item["id"], "ruleset": ruleset_rel, "reads": resolved})
    _load_entry(plugin_path, state_path=state_path)
    return {"plugin": spec["id"], "ruleset": ruleset_rel, "entry": spec["entry"], "decisions": out}


def evaluate_judge(plugin_path: str | Path, item: dict, start, end,
                   *, timeout_s: float | None = None,
                   state_path: str | Path | None = None) -> tuple[dict | None, str | None, dict]:
    plugin_id = Path(plugin_path).stem
    try:
        spec, ruleset_rel, _ruleset_data, rs = load_judge_ruleset(plugin_path, state_path=state_path)
        fn = _load_entry(plugin_path, state_path=state_path)
        provenance = judge_provenance(plugin_path, state_path=state_path)
        event, reason = plugin_state.call_with_timeout(fn, timeout_s, item, start, end, ruleset=rs)
        return event, reason, {"plugin": spec["id"], "ruleset": ruleset_rel, "provenance": provenance}
    except plugin_state.PluginTimeoutError as exc:
        return None, "%s: %s" % (exc.code, exc.message), {
            "plugin": plugin_id, "error_code": exc.code, "message": exc.message,
        }
    except plugin_state.PluginRejected as exc:
        return None, "%s: %s" % (exc.code, exc.message), {
            "plugin": exc.plugin_id or plugin_id, "error_code": exc.code, "message": exc.message,
        }
    except Exception as exc:  # noqa: BLE001 - 执行期失败隔离
        message = "%s: %s" % (type(exc).__name__, exc)
        return None, "%s: %s" % (plugin_state.PLUGIN_RUNTIME_ERROR, message), {
            "plugin": plugin_id, "error_code": plugin_state.PLUGIN_RUNTIME_ERROR, "message": message,
        }


def _load_factor_module(spec: dict) -> object:
    impl_rel = spec.get("implementation")
    impl_file = _repo_rel_path(impl_rel)
    if not impl_file.is_file():
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "因子实现文件不存在：" + str(impl_rel), spec.get("id"), "factor",
        )
    tree = ast.parse(impl_file.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in FACTOR_ALLOWED_IMPORTS:
                    raise PluginContractError(
                        plugin_state.PLUGIN_CONTRACT_INVALID,
                        "因子实现导入了非纯计算模块：" + alias.name, spec.get("id"), "factor",
                    )
        elif isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            if root not in FACTOR_ALLOWED_IMPORTS:
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID,
                    "因子实现导入了非纯计算模块：" + node.module, spec.get("id"), "factor",
                )
    mod_spec = importlib.util.spec_from_file_location("mnx_factor_" + str(spec["id"]), impl_file)
    if mod_spec is None or mod_spec.loader is None:
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "无法加载因子实现：" + str(impl_rel), spec.get("id"), "factor",
        )
    module = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(module)
    fn = getattr(module, spec.get("function", ""), None)
    if not callable(fn):
        raise PluginContractError(
            plugin_state.PLUGIN_CONTRACT_INVALID, "因子实现缺少可调用函数：" + str(spec.get("function")),
            spec.get("id"), "factor",
        )
    return fn


def run_factor(plugin_path: str | Path, inputs: dict, params: dict | None = None,
               *, timeout_s: float | None = None,
               state_path: str | Path | None = None) -> dict:
    plugin_id = Path(plugin_path).stem
    try:
        spec, _path = gate_plugin(plugin_path, expected_kind="factor", state_path=state_path)
        plugin_id = spec["id"]
        inputs_decl = spec.get("inputs") or []
        params_decl = spec.get("params") or []
        outputs_decl = spec.get("outputs") or []
        if not isinstance(inputs, dict):
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "因子输入必须是对象", plugin_id, "factor",
            )
        input_names = {item.get("name") for item in inputs_decl if isinstance(item, dict)}
        extra_inputs = set(inputs) - input_names
        if extra_inputs:
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID,
                "因子输入含未声明键：" + ",".join(sorted(extra_inputs)), plugin_id, "factor",
            )
        for item in inputs_decl:
            if isinstance(item, dict) and item.get("required") and item.get("name") not in inputs:
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID,
                    "因子缺少必填输入：" + str(item.get("name")), plugin_id, "factor",
                )
        merged_params = {}
        for item in params_decl:
            if isinstance(item, dict) and "name" in item:
                if "default" in item:
                    merged_params[item["name"]] = item["default"]
        if params is not None:
            if not isinstance(params, dict):
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID, "因子参数必须是对象", plugin_id, "factor",
                )
            extra_params = set(params) - set(merged_params)
            if extra_params:
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID,
                    "因子参数含未声明键：" + ",".join(sorted(extra_params)), plugin_id, "factor",
                )
            merged_params.update(params)
        fn = _load_factor_module(spec)
        result = plugin_state.call_with_timeout(fn, timeout_s, inputs, merged_params)
        if not isinstance(result, dict):
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "因子函数必须返回对象", plugin_id, "factor",
            )
        out_names = [item.get("name") for item in outputs_decl if isinstance(item, dict)]
        if set(result.keys()) != set(out_names):
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID,
                "因子输出键与声明不一致：期望 %s，实际 %s" % (sorted(out_names), sorted(result.keys())),
                plugin_id, "factor",
            )
        return {"ok": True, "factor_id": spec["id"], "result": result}
    except ValueError as exc:
        return {"ok": False, "factor_id": plugin_id, "error_code": "FACTOR_ERROR", "message": str(exc)}
    except plugin_state.PluginTimeoutError as exc:
        return {"ok": False, "factor_id": plugin_id, "error_code": exc.code, "message": exc.message}
    except plugin_state.PluginRejected as exc:
        return {
            "ok": False, "factor_id": exc.plugin_id or plugin_id,
            "error_code": exc.code, "message": exc.message,
        }
    except Exception as exc:  # noqa: BLE001 - 执行期失败隔离
        return {
            "ok": False, "factor_id": plugin_id,
            "error_code": plugin_state.PLUGIN_RUNTIME_ERROR,
            "message": "%s: %s" % (type(exc).__name__, exc),
        }


def run_factor_examples(plugin_path: str | Path, *, state_path: str | Path | None = None,
                        timeout_s: float | None = None) -> list[dict]:
    spec, _path = gate_plugin(plugin_path, expected_kind="factor", state_path=state_path)
    out = []
    for idx, example in enumerate(spec.get("examples") or []):
        if not isinstance(example, dict):
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "examples[%d] 必须是对象" % idx, spec.get("id"), "factor",
            )
        payload = example.get("input")
        if not isinstance(payload, dict):
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "examples[%d].input 必须是对象" % idx,
                spec.get("id"), "factor",
            )
        inputs = payload.get("inputs")
        params = payload.get("params")
        if not isinstance(inputs, dict):
            raise PluginContractError(
                plugin_state.PLUGIN_CONTRACT_INVALID, "examples[%d].input.inputs 必须是对象" % idx,
                spec.get("id"), "factor",
            )
        outcome = run_factor(
            plugin_path, inputs, params if isinstance(params, dict) else {},
            state_path=state_path, timeout_s=timeout_s,
        )
        expected = example.get("expect")
        ok = bool(outcome.get("ok")) and outcome.get("result") == expected
        out.append({
            "example": example.get("id", str(idx)),
            "ok": ok,
            "got": outcome.get("result") if outcome.get("ok") else outcome,
            "expect": expected,
        })
    return out


class PluginRun:
    """一次宿主运行：门禁 → 启停判断 → 执行隔离；同一次运行内 failed 的插件不再重试。"""

    def __init__(self, *, state_path: str | Path | None = None, timeout_s: float | None = None):
        self.state_path = state_path
        self.timeout_s = plugin_state.DEFAULT_CALL_TIMEOUT_S if timeout_s is None else float(timeout_s)
        self.statuses: dict = {}
        self.rejects: list[dict] = []
        self.failed: dict = {}
        self.disabled: set = set()

    @staticmethod
    def _plugin_id(path: str | Path) -> str:
        return Path(path).stem

    def _skip_if_terminal(self, plugin_id: str, kind: str) -> dict | None:
        if plugin_id in self.failed:
            return {
                "ok": False, "plugin_id": plugin_id, "skipped": True,
                "error_code": self.failed[plugin_id],
                "message": "本次运行已失败，不再重试",
            }
        if plugin_id in self.disabled:
            return {
                "ok": False, "plugin_id": plugin_id, "skipped": True, "disabled": True,
                "error_code": plugin_state.PLUGIN_DISABLED,
                "message": "插件已被启停表禁用",
            }
        return None

    def _record_reject(self, plugin_id: str, kind: str, code: str, message: str) -> dict:
        record = plugin_state.reject_record(plugin_id, kind, code, message)
        self.rejects.append(record)
        self.failed[plugin_id] = code
        self.statuses[plugin_id] = {
            "kind": kind, "status": "failed", "error_code": code, "message": record["message"],
        }
        return record

    def _record_disabled(self, plugin_id: str, kind: str, message: str) -> None:
        self.disabled.add(plugin_id)
        self.statuses[plugin_id] = {
            "kind": kind, "status": "disabled",
            "error_code": plugin_state.PLUGIN_DISABLED, "message": message[:300],
        }
        self.rejects.append(plugin_state.reject_record(
            plugin_id, kind, plugin_state.PLUGIN_DISABLED, message,
        ))

    def gate(self, path: str | Path, kind: str) -> dict:
        plugin_id = self._plugin_id(path)
        skipped = self._skip_if_terminal(plugin_id, kind)
        if skipped:
            return skipped
        try:
            if kind == "judge":
                gate_plugin(path, "judge", state_path=self.state_path)
            elif kind == "factor":
                gate_plugin(path, "factor", state_path=self.state_path)
            elif kind == "panel":
                gate_panel(path, state_path=self.state_path)
            elif kind == "operator":
                from omninexus import ai_operator
                ai_operator.gate_operator(path, state_path=self.state_path)
            else:
                raise PluginContractError(
                    plugin_state.PLUGIN_CONTRACT_INVALID, "未知插件品类：" + str(kind), plugin_id, kind,
                )
        except plugin_state.PluginRejected as exc:
            if exc.code == plugin_state.PLUGIN_DISABLED:
                self._record_disabled(plugin_id, kind, exc.message)
                return {
                    "ok": False, "plugin_id": plugin_id, "disabled": True,
                    "error_code": exc.code, "message": exc.message,
                }
            self._record_reject(plugin_id, kind, exc.code, exc.message)
            return {"ok": False, "plugin_id": plugin_id, "error_code": exc.code, "message": exc.message}
        except Exception as exc:  # noqa: BLE001 - 门禁失败隔离
            message = "%s: %s" % (type(exc).__name__, exc)
            self._record_reject(plugin_id, kind, plugin_state.PLUGIN_RUNTIME_ERROR, message)
            return {
                "ok": False, "plugin_id": plugin_id,
                "error_code": plugin_state.PLUGIN_RUNTIME_ERROR, "message": message,
            }
        self.statuses[plugin_id] = {"kind": kind, "status": "ok"}
        return {"ok": True, "plugin_id": plugin_id, "kind": kind}

    def run_judge(self, path: str | Path, item: dict, start, end) -> dict:
        plugin_id = self._plugin_id(path)
        skipped = self._skip_if_terminal(plugin_id, "judge")
        if skipped:
            return skipped
        gated = self.gate(path, "judge")
        if not gated.get("ok"):
            return gated
        event, reason, provenance = evaluate_judge(
            path, item, start, end, timeout_s=self.timeout_s, state_path=self.state_path,
        )
        if isinstance(provenance, dict) and provenance.get("error_code"):
            code = provenance["error_code"]
            message = provenance.get("message") or str(reason)
            self._record_reject(plugin_id, "judge", code, message)
            return {"ok": False, "plugin_id": plugin_id, "error_code": code, "message": message}
        return {
            "ok": True, "plugin_id": plugin_id, "event": event,
            "reason": reason, "provenance": provenance,
        }

    def run_factor(self, path: str | Path, inputs: dict, params: dict | None = None) -> dict:
        plugin_id = self._plugin_id(path)
        skipped = self._skip_if_terminal(plugin_id, "factor")
        if skipped:
            return skipped
        gated = self.gate(path, "factor")
        if not gated.get("ok"):
            return gated
        outcome = run_factor(
            path, inputs, params, timeout_s=self.timeout_s, state_path=self.state_path,
        )
        if not outcome.get("ok"):
            self._record_reject(
                plugin_id, "factor",
                outcome.get("error_code", plugin_state.PLUGIN_RUNTIME_ERROR),
                outcome.get("message", ""),
            )
        return outcome

    def run_operator(self, path: str | Path, task: dict) -> dict:
        plugin_id = self._plugin_id(path)
        skipped = self._skip_if_terminal(plugin_id, "operator")
        if skipped:
            return skipped
        gated = self.gate(path, "operator")
        if not gated.get("ok"):
            return gated
        from omninexus import ai_operator
        outcome = ai_operator.run_task(path, task, state_path=self.state_path)
        if not outcome.get("ok"):
            self._record_reject(
                plugin_id, "operator",
                outcome.get("error_code", plugin_state.PLUGIN_RUNTIME_ERROR),
                outcome.get("message", ""),
            )
        return outcome

    def run_panel(self, path: str | Path) -> dict:
        return self.gate(path, "panel")

    def result(self) -> dict:
        return {
            "status": "ok",
            "plugins": self.statuses,
            "rejects": self.rejects,
            "timeout_s": self.timeout_s,
        }


def _factor_smoke_args(path: str | Path) -> tuple[dict, dict]:
    try:
        spec = plugin_state.read_declaration(path)
    except plugin_state.PluginRejected:
        return {"values": [1, 2, 3, 4]}, {}
    examples = spec.get("examples")
    if isinstance(examples, list) and examples and isinstance(examples[0], dict):
        payload = examples[0].get("input") or {}
        if isinstance(payload, dict):
            return payload.get("inputs") or {}, payload.get("params") or {}
    return {"values": [1, 2, 3, 4]}, {}


def _smoke_item() -> dict:
    return {
        "title": "宿主整链冒烟：示例公告",
        "date": "2026-12-01T00:00:00Z",
        "link": "https://example.com/smoke",
        "excerpt": "宿主整链冒烟摘要，仅用于验证插件隔离不影响整链产出。",
        "fetched_at_utc": "2026-12-01T00:00:00Z",
        "source_id": "smoke",
        "source_name": "smoke",
        "url_kind": "official",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="判据/因子插件通用宿主（共用层）")
    sub = parser.add_subparsers(dest="kind", required=True)
    p_judge = sub.add_parser("judge", help="输出判据插件的规则集来源与样本核验结果")
    p_judge.add_argument("plugin")
    p_factor = sub.add_parser("factor", help="运行因子插件的声明 examples")
    p_factor.add_argument("plugin")
    p_chain = sub.add_parser("chain", help="跑宿主整链：门禁、启停判断、执行隔离")
    p_chain.add_argument("--judge", action="append", default=[])
    p_chain.add_argument("--factor", action="append", default=[])
    p_chain.add_argument("--panel", action="append", default=[])
    p_chain.add_argument("--operator", action="append", default=[])
    p_chain.add_argument("--state", default=None, help="启停表路径（默认按 workspace 规则解析）")
    p_chain.add_argument("--timeout-s", type=float, default=None)
    args = parser.parse_args(argv)
    try:
        if args.kind == "judge":
            spec, ruleset_rel, _ruleset_data, _rs = load_judge_ruleset(args.plugin)
            provenance = judge_provenance(args.plugin)
            payload = {
                "ok": True,
                "plugin": spec["id"],
                "ruleset": ruleset_rel,
                "entry": spec["entry"],
                "decisions": provenance["decisions"],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if args.kind == "factor":
            results = run_factor_examples(args.plugin)
            ok = all(item["ok"] for item in results)
            print(json.dumps({"plugin": args.plugin, "examples": results, "ok": ok}, ensure_ascii=False, indent=2))
            return 0 if ok else 1
        run = PluginRun(state_path=args.state, timeout_s=args.timeout_s)
        for path in args.panel:
            run.run_panel(path)
        operator_task = {
            "task_id": "plugin-chain-smoke", "op": "file_stats",
            "path": "data/align_check.csv", "read_only": True,
        }
        for path in args.operator:
            run.run_operator(path, operator_task)
        for path in args.judge:
            run.run_judge(path, _smoke_item(), dt.date(2026, 11, 1), dt.date(2026, 12, 31))
        for path in args.factor:
            inputs, params = _factor_smoke_args(path)
            run.run_factor(path, inputs, params)
        payload = run.result()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["status"] == "ok" else 1
    except PluginContractError as exc:
        print(json.dumps({"ok": False, "error_code": exc.code, "message": exc.message}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
