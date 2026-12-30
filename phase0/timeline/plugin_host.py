# -*- coding: utf-8 -*-
"""判据 / 因子插件通用宿主（共用层：只做加载、调度、IO 与输出格式）。

契约见 contracts/plugin_judge_factor.md。硬约束（AGENTS.md R24）：
- 本文件不写任何判据词表、门槛或拒绝码，也不按语言写分支；
- 判据全部来自插件声明引用的规则集，每条判定读规则集哪一项由 decisions[].reads 声明并在此解析；
- 新增判据/因子插件只新增声明（因子另加实现），本文件与 timeline.py / core.py 不必改动。
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TIMELINE_DIR = Path(__file__).resolve().parent
if str(TIMELINE_DIR) not in sys.path:
    sys.path.insert(0, str(TIMELINE_DIR))

import timeline  # noqa: E402

JUDGE_KEYS = ("schema_version", "kind", "id", "name", "ruleset", "entry", "decisions")
FACTOR_KEYS = ("schema_version", "kind", "id", "name", "implementation", "function", "inputs", "outputs", "examples")
FACTOR_ALLOWED_IMPORTS = {
    "__future__", "math", "statistics", "decimal", "fractions", "typing", "numpy", "pandas",
}


class PluginContractError(Exception):
    """插件声明/实现不符合契约或运行失败（响亮失败，不设静默默认值）。"""


def _repo_rel_path(rel: str, base: Path = ROOT) -> Path:
    if not isinstance(rel, str) or not rel:
        raise PluginContractError("缺少仓库相对路径")
    if rel.startswith(("/", "\\")) or ":" in rel or ".." in Path(rel).parts:
        raise PluginContractError("路径必须是仓库相对路径且不含 '..'：" + repr(rel))
    target = (base / rel).resolve()
    try:
        target.relative_to(base.resolve())
    except ValueError as exc:
        raise PluginContractError("路径越出仓库：" + repr(rel)) from exc
    return target


def load_plugin(path: str | Path, expected_kind: str | None = None) -> tuple[dict, Path]:
    plugin_path = Path(path)
    if not plugin_path.is_absolute():
        plugin_path = (ROOT / plugin_path).resolve()
    try:
        spec = json.loads(plugin_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise PluginContractError("读取插件声明失败：%s" % exc) from exc
    except json.JSONDecodeError as exc:
        raise PluginContractError("插件声明不是合法 JSON：%s" % exc) from exc
    if not isinstance(spec, dict):
        raise PluginContractError("插件声明顶层必须是 JSON 对象")
    kind = spec.get("kind")
    if expected_kind and kind != expected_kind:
        raise PluginContractError("插件 kind 应为 %s，实际 %r" % (expected_kind, kind))
    if kind not in {"judge", "factor"}:
        raise PluginContractError("本宿主只加载 judge / factor 插件，实际 kind=%r" % (kind,))
    if spec.get("id") != plugin_path.stem:
        raise PluginContractError("插件 id=%r 与文件名 stem=%r 不一致" % (spec.get("id"), plugin_path.stem))
    if spec.get("schema_version") != 1:
        raise PluginContractError("schema_version 必须为 1")
    if kind == "judge":
        for key in JUDGE_KEYS:
            if key not in spec:
                raise PluginContractError("判据插件缺少必填键 " + key)
        if "lang" in spec:
            raise PluginContractError("判据插件声明不得带 lang（语言唯一 owner 是规则集）")
    else:
        for key in FACTOR_KEYS:
            if key not in spec:
                raise PluginContractError("因子插件缺少必填键 " + key)
        if "lang" in spec:
            raise PluginContractError("因子插件声明不得带 lang（因子不按语言分支）")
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
        raise PluginContractError("reads 路径必须是非空字符串")
    parts = expr.split(".")
    vals = _resolve_parts(ruleset_data, parts)
    if vals is None or not vals:
        raise PluginContractError("reads 路径在规则集中解析不到：" + expr)
    for value in vals:
        if not _usable(value):
            raise PluginContractError("reads 路径解析到空值：" + expr)
    return vals


def _preview(vals: list):
    value = vals[0] if len(vals) == 1 else vals
    if isinstance(value, (list, dict)):
        return "list[%d]" % len(value) if isinstance(value, list) else "object[%d]" % len(value)
    if isinstance(value, str):
        return value[:60]
    return value


def load_judge_ruleset(plugin_path: str | Path) -> tuple[dict, str, dict, "timeline.Ruleset"]:
    spec, path = load_plugin(plugin_path, expected_kind="judge")
    ruleset_file = _repo_rel_path(spec["ruleset"])
    if not ruleset_file.is_file():
        raise PluginContractError("规则集文件不存在：" + spec["ruleset"])
    try:
        ruleset_data = json.loads(ruleset_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PluginContractError("规则集读取失败：%s" % exc) from exc
    if not isinstance(ruleset_data, dict):
        raise PluginContractError("规则集顶层必须是对象")
    if "lang" not in ruleset_data:
        raise PluginContractError("规则集缺少 lang（语言由规则集 owner）")
    try:
        rs = timeline.Ruleset(ruleset_data)
    except (KeyError, TypeError, ValueError) as exc:
        raise PluginContractError("规则集无法构造 Ruleset：%s: %s" % (type(exc).__name__, exc)) from exc
    return spec, spec["ruleset"], ruleset_data, rs


def _load_entry(plugin_path: str | Path):
    spec, _ = load_plugin(plugin_path, expected_kind="judge")
    entry = spec.get("entry")
    if not isinstance(entry, str) or ":" not in entry:
        raise PluginContractError("entry 必须形如 <仓库相对路径>:<函数名>")
    module_rel, func_name = entry.rsplit(":", 1)
    module_file = _repo_rel_path(module_rel)
    if not module_file.is_file():
        raise PluginContractError("entry 文件不存在：" + module_rel)
    try:
        tree = ast.parse(module_file.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        raise PluginContractError("entry 文件无法解析：%s" % exc) from exc
    defined = any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name for node in tree.body)
    if not defined:
        raise PluginContractError("entry 函数未在文件中定义：" + entry)
    if module_file == (TIMELINE_DIR / "timeline.py").resolve():
        fn = getattr(timeline, func_name, None)
    else:
        mod_spec = importlib.util.spec_from_file_location("mnx_plugin_entry", module_file)
        if mod_spec is None or mod_spec.loader is None:
            raise PluginContractError("无法加载 entry 模块：" + module_rel)
        module = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(module)
        fn = getattr(module, func_name, None)
    if not callable(fn):
        raise PluginContractError("entry 不可调用：" + entry)
    return fn


def judge_provenance(plugin_path: str | Path) -> dict:
    spec, ruleset_rel, ruleset_data, _rs = load_judge_ruleset(plugin_path)
    decisions = spec.get("decisions")
    if not isinstance(decisions, list) or not decisions:
        raise PluginContractError("decisions 必须是非空数组")
    seen = set()
    out = []
    for idx, item in enumerate(decisions):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item.get("id"):
            raise PluginContractError("decisions[%d] 缺少非空 id" % idx)
        if item["id"] in seen:
            raise PluginContractError("decisions id 重复：" + item["id"])
        seen.add(item["id"])
        reads = item.get("reads")
        if not isinstance(reads, list) or not reads or not all(isinstance(x, str) and x for x in reads):
            raise PluginContractError("decisions[%d].reads 必须是非空字符串数组" % idx)
        resolved = []
        for expr in reads:
            vals = resolve_ruleset_read(ruleset_data, expr)
            resolved.append({"path": expr, "count": len(vals), "preview": _preview(vals)})
        out.append({"decision": item["id"], "ruleset": ruleset_rel, "reads": resolved})
    _load_entry(plugin_path)
    return {"plugin": spec["id"], "ruleset": ruleset_rel, "entry": spec["entry"], "decisions": out}


def evaluate_judge(plugin_path: str | Path, item: dict, start, end) -> tuple[dict | None, str | None, dict]:
    spec, ruleset_rel, _ruleset_data, rs = load_judge_ruleset(plugin_path)
    fn = _load_entry(plugin_path)
    provenance = judge_provenance(plugin_path)
    event, reason = fn(item, start, end, ruleset=rs)
    return event, reason, {"plugin": spec["id"], "ruleset": ruleset_rel, "provenance": provenance}


def _load_factor_module(spec: dict) -> object:
    impl_rel = spec.get("implementation")
    impl_file = _repo_rel_path(impl_rel)
    if not impl_file.is_file():
        raise PluginContractError("因子实现文件不存在：" + str(impl_rel))
    tree = ast.parse(impl_file.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in FACTOR_ALLOWED_IMPORTS:
                    raise PluginContractError("因子实现导入了非纯计算模块：" + alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            if root not in FACTOR_ALLOWED_IMPORTS:
                raise PluginContractError("因子实现导入了非纯计算模块：" + node.module)
    mod_spec = importlib.util.spec_from_file_location("mnx_factor_" + str(spec["id"]), impl_file)
    if mod_spec is None or mod_spec.loader is None:
        raise PluginContractError("无法加载因子实现：" + str(impl_rel))
    module = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(module)
    fn = getattr(module, spec.get("function", ""), None)
    if not callable(fn):
        raise PluginContractError("因子实现缺少可调用函数：" + str(spec.get("function")))
    return fn


def run_factor(plugin_path: str | Path, inputs: dict, params: dict | None = None) -> dict:
    try:
        spec, _path = load_plugin(plugin_path, expected_kind="factor")
        inputs_decl = spec.get("inputs") or []
        params_decl = spec.get("params") or []
        outputs_decl = spec.get("outputs") or []
        if not isinstance(inputs, dict):
            raise PluginContractError("因子输入必须是对象")
        input_names = {item.get("name") for item in inputs_decl if isinstance(item, dict)}
        extra_inputs = set(inputs) - input_names
        if extra_inputs:
            raise PluginContractError("因子输入含未声明键：" + ",".join(sorted(extra_inputs)))
        for item in inputs_decl:
            if isinstance(item, dict) and item.get("required") and item.get("name") not in inputs:
                raise PluginContractError("因子缺少必填输入：" + str(item.get("name")))
        merged_params = {}
        for item in params_decl:
            if isinstance(item, dict) and "name" in item:
                if "default" in item:
                    merged_params[item["name"]] = item["default"]
        if params is not None:
            if not isinstance(params, dict):
                raise PluginContractError("因子参数必须是对象")
            extra_params = set(params) - set(merged_params)
            if extra_params:
                raise PluginContractError("因子参数含未声明键：" + ",".join(sorted(extra_params)))
            merged_params.update(params)
        fn = _load_factor_module(spec)
        result = fn(inputs, merged_params)
        if not isinstance(result, dict):
            raise PluginContractError("因子函数必须返回对象")
        out_names = [item.get("name") for item in outputs_decl if isinstance(item, dict)]
        if set(result.keys()) != set(out_names):
            raise PluginContractError(
                "因子输出键与声明不一致：期望 %s，实际 %s" % (sorted(out_names), sorted(result.keys()))
            )
        return {"ok": True, "factor_id": spec["id"], "result": result}
    except ValueError as exc:
        return {"ok": False, "error_code": "FACTOR_ERROR", "message": str(exc)}
    except PluginContractError as exc:
        return {"ok": False, "error_code": "FACTOR_CONTRACT_ERROR", "message": str(exc)}


def run_factor_examples(plugin_path: str | Path) -> list[dict]:
    spec, _path = load_plugin(plugin_path, expected_kind="factor")
    out = []
    for idx, example in enumerate(spec.get("examples") or []):
        if not isinstance(example, dict):
            raise PluginContractError("examples[%d] 必须是对象" % idx)
        payload = example.get("input")
        if not isinstance(payload, dict):
            raise PluginContractError("examples[%d].input 必须是对象" % idx)
        inputs = payload.get("inputs")
        params = payload.get("params")
        if not isinstance(inputs, dict):
            raise PluginContractError("examples[%d].input.inputs 必须是对象" % idx)
        outcome = run_factor(plugin_path, inputs, params if isinstance(params, dict) else {})
        expected = example.get("expect")
        ok = bool(outcome.get("ok")) and outcome.get("result") == expected
        out.append({
            "example": example.get("id", str(idx)),
            "ok": ok,
            "got": outcome.get("result") if outcome.get("ok") else outcome,
            "expect": expected,
        })
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="判据/因子插件通用宿主（共用层）")
    sub = parser.add_subparsers(dest="kind", required=True)
    p_judge = sub.add_parser("judge", help="输出判据插件的规则集来源与样本核验结果")
    p_judge.add_argument("plugin")
    p_factor = sub.add_parser("factor", help="运行因子插件的声明 examples")
    p_factor.add_argument("plugin")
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
        results = run_factor_examples(args.plugin)
        ok = all(item["ok"] for item in results)
        print(json.dumps({"plugin": args.plugin, "examples": results, "ok": ok}, ensure_ascii=False, indent=2))
        return 0 if ok else 1
    except PluginContractError as exc:
        print(json.dumps({"ok": False, "error_code": "PLUGIN_CONTRACT_ERROR", "message": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
