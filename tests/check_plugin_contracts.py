# -*- coding: utf-8 -*-
"""清单外品类插件契约校验器（C3）：judge / factor / panel / ai_operator。

契约文本：
- contracts/plugin_judge_factor.md
- contracts/plugin_panel.md
- contracts/plugin_ai_operator.md

用法：
  python tests/check_plugin_contracts.py
  python tests/check_plugin_contracts.py --plugin plugins/example_judge.json

退出码：0 全部通过；1 契约违反；2 文件读取或 JSON 解析失败。
报错格式：[FAIL] <文件> :: <JSON 路径> :: <原因与后果>
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGINS_DIR = ROOT / "plugins"
TIMELINE_PY = ROOT / "phase0" / "timeline" / "timeline.py"
PLUGIN_HOST_PY = ROOT / "phase0" / "timeline" / "plugin_host.py"
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
KINDS = {"judge", "factor", "panel", "ai_operator"}
PLUGIN_PROTOCOL = "mnx-plugin/1"

JUDGE_ALLOWED = {
    "protocol", "default_enabled", "schema_version", "kind", "id", "name", "description",
    "ruleset", "entry", "decisions",
}
JUDGE_RULESET_COPY = {"lang", "actions", "action_patterns", "gates", "reject_codes", "samples", "filters"}

FACTOR_ALLOWED = {
    "protocol", "default_enabled", "schema_version", "kind", "id", "name", "description",
    "implementation", "function", "inputs", "params", "outputs", "examples",
}
FACTOR_TYPES = {"number[]", "number", "integer", "string", "boolean"}
FACTOR_ALLOWED_IMPORTS = {"__future__", "math", "statistics", "decimal", "fractions", "typing", "numpy", "pandas"}
FACTOR_FORBIDDEN_CALLS = {"open", "write_text", "write_bytes", "unlink", "remove", "rename", "replace", "mkdir", "system"}

PANEL_ALLOWED = {
    "protocol", "default_enabled", "schema_version", "kind", "id", "name", "description",
    "surface", "min_w", "min_h", "default_w", "default_h", "content",
}
PANEL_SURFACES = {"home", "judgments", "any"}
PANEL_FORBIDDEN = {
    "judgement", "thresholds", "pass_corr", "noise_band", "ruleset", "gate", "gate_rule",
    "width_px", "height_px",
}
PANEL_CONTENT_KEYS = {"type", "title", "text", "items"}
PANEL_ITEM_KEYS = {
    "list": {"label", "value"},
    "kv": {"key", "value"},
}

OPERATOR_ALLOWED = {
    "protocol", "default_enabled", "schema_version", "kind", "id", "name", "description",
    "transport", "command", "permissions", "timeout_s", "input_contract", "output_contract",
    "failure_policy",
}
OPERATOR_PLACEHOLDERS = {"{python}", "{repo}"}
OPERATOR_REQUIRED_TASK = {"task_id", "op", "path", "read_only"}
OPERATOR_ALLOWED_TASK = OPERATOR_REQUIRED_TASK | {"params"}
OPERATOR_FAILURE_POLICY = {
    "timeout": {"fail_closed"},
    "nonzero_exit": {"fail_closed"},
    "invalid_json": {"reject"},
    "permission_violation": {"reject"},
}
OPERATOR_FORBIDDEN_IMPORTS = {"requests", "urllib", "socket", "http", "subprocess", "shutil", "ftplib", "telnetlib"}
OPERATOR_FORBIDDEN_CALLS = {"write_text", "write_bytes", "unlink", "remove", "rename", "mkdir", "system", "rmdir"}

# R24：timeline.py 中允许出现语言标识的只是规则集装载/来源登记/CLI 入口，判据函数一律不得出现。
TIMELINE_LANG_ALLOWED_FUNCS = {"__init__", "validate_lang", "load_ruleset", "list_sources", "run", "main"}


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def load_ruleset_validator():
    module_path = Path(__file__).resolve().parent / "check_ruleset_contract.py"
    spec = importlib.util.spec_from_file_location("check_ruleset_contract", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class Validator:
    def __init__(self):
        self.failures: list[tuple[str, str, str]] = []
        self.load_errors: list[tuple[str, str]] = []
        self._ruleset_validator = None

    # ---- 通用 ----
    def fail(self, relpath: str, pointer: str, reason: str) -> None:
        self.failures.append((relpath, pointer, reason))

    def check_repo_rel(self, relpath: str, pointer: str, *, must_exist: bool = True, want_file: bool = True) -> Path | None:
        if not isinstance(relpath, str) or not relpath:
            self.fail(relpath if isinstance(relpath, str) else "?", pointer, "必须是非空仓库相对路径")
            return None
        if relpath.startswith(("/", "\\")) or ":" in relpath or ".." in Path(relpath).parts:
            self.fail("<plugin>", pointer, "必须是仓库相对路径且不含 '..'：" + repr(relpath))
            return None
        target = (ROOT / relpath).resolve()
        try:
            target.relative_to(ROOT.resolve())
        except ValueError:
            self.fail("<plugin>", pointer, "路径越出仓库：" + repr(relpath))
            return None
        if must_exist:
            if not target.exists():
                self.fail("<plugin>", pointer, "路径不存在：" + relpath)
                return None
            if want_file and not target.is_file():
                self.fail("<plugin>", pointer, "期望文件但指向目录：" + relpath)
                return None
        return target

    # ---- R24 / 语言中立 ----
    def _contains_language_token(self, node) -> bool:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id in {"lang", "language"}:
                return True
            if isinstance(sub, ast.Attribute) and sub.attr in {"lang", "language"}:
                return True
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and sub.value in {"zh", "en"}:
                return True
        return False

    def _check_condition_language_branch(self, relpath: str, tree: ast.AST, pointer: str) -> None:
        for node in ast.walk(tree):
            if isinstance(node, (ast.If, ast.IfExp)) and self._contains_language_token(node.test):
                self.fail(relpath, pointer, "出现以语言为条件的分支（R24：判据只能来自规则集）")
                return
            if isinstance(node, ast.Compare) and self._contains_language_token(node):
                self.fail(relpath, pointer, "出现以语言为条件的比较（R24：判据只能来自规则集）")
                return

    def _timeline_judgement_language_free(self, relpath: str) -> None:
        if not TIMELINE_PY.is_file():
            self.fail(relpath, "$.ruleset", "phase0/timeline/timeline.py 不存在")
            return
        tree = ast.parse(TIMELINE_PY.read_text(encoding="utf-8"))
        hits = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if node.name in TIMELINE_LANG_ALLOWED_FUNCS:
                    continue
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Name) and sub.id in {"lang", "language"}:
                        hits.append(node.name)
                        break
                    if isinstance(sub, ast.Attribute) and sub.attr in {"lang", "language"}:
                        hits.append(node.name)
                        break
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and sub.value in {"zh", "en"}:
                        hits.append(node.name)
                        break
        for name in sorted(set(hits)):
            self.fail(relpath, "$.entry", "timeline.py 判据函数 %s 出现语言条件引用（R24）" % name)

    # ---- judge ----
    def _resolve_read(self, data, expr: str):
        def resolve(node, parts):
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
                    vals = resolve(item, rest)
                    if vals is None:
                        return None
                    out.extend(vals)
                return out
            if not isinstance(node, dict) or head not in node:
                return None
            return resolve(node[head], rest)

        vals = resolve(data, expr.split("."))
        if vals is None or not vals:
            return False
        for value in vals:
            if value is None:
                return False
            if isinstance(value, (str, list, dict)) and len(value) == 0:
                return False
        return True

    def _check_common_header(self, file_rel: str, spec: dict) -> None:
        if spec.get("protocol") != PLUGIN_PROTOCOL:
            self.fail(
                file_rel, "$.protocol",
                "必须为 %s（缺失或不支持时宿主拒绝 PLUGIN_PROTOCOL_UNSUPPORTED）" % PLUGIN_PROTOCOL,
            )
        if not isinstance(spec.get("default_enabled"), bool):
            self.fail(file_rel, "$.default_enabled", "必须是布尔（启停表未记录时读取）")

    def _require_keys(self, file_rel: str, spec: dict, keys: tuple) -> None:
        for key in keys:
            if key not in spec:
                self.fail(file_rel, "$." + key, "缺少必填字段")

    def validate_judge(self, file_rel: str, spec: dict, stem: str) -> None:
        for key in spec:
            if key not in JUDGE_ALLOWED:
                if key in JUDGE_RULESET_COPY:
                    self.fail(file_rel, "$." + key, "判据副本键不得进入插件声明（唯一 owner 是规则集，R3/R24）")
                else:
                    self.fail(file_rel, "$." + key, "契约外字段")
        self._check_common_header(file_rel, spec)
        self._require_keys(file_rel, spec, ("schema_version", "kind", "id", "name", "ruleset", "entry", "decisions"))
        if spec.get("schema_version") != 1:
            self.fail(file_rel, "$.schema_version", "必须为 1")
        if spec.get("id") != stem or not ID_PATTERN.match(str(spec.get("id", ""))):
            self.fail(file_rel, "$.id", "id 必须等于文件名 stem 且匹配 ^[a-z0-9][a-z0-9_-]*$")
        if not isinstance(spec.get("name"), str) or not spec.get("name"):
            self.fail(file_rel, "$.name", "必须是非空字符串")
        if "description" in spec and not isinstance(spec["description"], str):
            self.fail(file_rel, "$.description", "必须是字符串")

        ruleset_rel = spec.get("ruleset")
        ruleset_path = self.check_repo_rel(ruleset_rel, "$.ruleset") if isinstance(ruleset_rel, str) else None
        ruleset_data = None
        if isinstance(ruleset_rel, str):
            if ruleset_path is None:
                self.fail(file_rel, "$.ruleset", "规则集路径不合法")
            else:
                try:
                    ruleset_data = json.loads(ruleset_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    self.load_errors.append((file_rel, "$.ruleset 无法读取规则集：%s" % exc))
                    ruleset_data = None
            if isinstance(ruleset_data, dict):
                self._check_judge_ruleset(file_rel, ruleset_rel, ruleset_data)

        entry = spec.get("entry")
        if not isinstance(entry, str) or ":" not in entry:
            self.fail(file_rel, "$.entry", "必须形如 <仓库相对路径>:<函数名>")
        else:
            module_rel, func_name = entry.rsplit(":", 1)
            module_path = self.check_repo_rel(module_rel, "$.entry")
            if module_path is not None:
                try:
                    tree = ast.parse(module_path.read_text(encoding="utf-8"))
                    defined = any(
                        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name
                        for node in tree.body
                    )
                except (OSError, SyntaxError) as exc:
                    self.fail(file_rel, "$.entry", "入口文件无法解析：%s" % exc)
                else:
                    if not defined:
                        self.fail(file_rel, "$.entry", "入口函数未在该文件定义：" + entry)
        self._timeline_judgement_language_free(file_rel)

        decisions = spec.get("decisions")
        if not isinstance(decisions, list) or not decisions:
            self.fail(file_rel, "$.decisions", "必须是非空数组")
            return
        seen = set()
        for idx, item in enumerate(decisions):
            ptr = "$.decisions[%d]" % idx
            if not isinstance(item, dict):
                self.fail(file_rel, ptr, "必须是对象")
                continue
            allowed = {"id", "reads"}
            for key in item:
                if key not in allowed:
                    self.fail(file_rel, ptr + "." + key, "decisions 只允许 id / reads")
            did = item.get("id")
            if not isinstance(did, str) or not did:
                self.fail(file_rel, ptr + ".id", "必须是非空字符串")
            elif did in seen:
                self.fail(file_rel, ptr + ".id", "decisions id 重复：" + did)
            else:
                seen.add(did)
            reads = item.get("reads")
            if not isinstance(reads, list) or not reads or not all(isinstance(x, str) and x for x in reads):
                self.fail(file_rel, ptr + ".reads", "必须是非空字符串数组")
                continue
            if isinstance(ruleset_data, dict):
                for read in reads:
                    if not self._resolve_read(ruleset_data, read):
                        self.fail(file_rel, ptr + ".reads", "规则集 %s 中解析不到 %r（判据来源不可核）" % (ruleset_rel, read))

    def _check_judge_ruleset(self, file_rel: str, ruleset_rel: str, data: dict) -> None:
        if self._ruleset_validator is None:
            self._ruleset_validator = load_ruleset_validator()
        contract_errors = self._ruleset_validator.ContractValidator(data, ruleset_rel).validate()
        if contract_errors:
            self.fail(file_rel, "$.ruleset", "%s 未通过规则集契约校验：%s" % (ruleset_rel, contract_errors[0]))
        for key in ("actions", "action_patterns", "gates", "reject_codes"):
            val = data.get(key)
            if not isinstance(val, (list, dict)) or len(val) == 0:
                self.fail(file_rel, "$.ruleset", "规则集 %s 缺少 R24 四件套之一：%s" % (ruleset_rel, key))
        samples = data.get("samples")
        if not isinstance(samples, dict):
            self.fail(file_rel, "$.ruleset", "规则集 %s 缺少 samples" % ruleset_rel)
        else:
            for group in ("positive", "negative"):
                rows = samples.get(group)
                if not isinstance(rows, list) or not rows:
                    self.fail(file_rel, "$.ruleset", "规则集 %s 缺少 samples.%s" % (ruleset_rel, group))
                    continue
                for idx, sample in enumerate(rows):
                    if not isinstance(sample, dict):
                        self.fail(file_rel, "$.ruleset", "规则集 %s samples.%s[%d] 必须是对象" % (ruleset_rel, group, idx))
                        continue
                    for key in ("text", "ref", "expect"):
                        if key not in sample or sample[key] in (None, "", [], {}):
                            self.fail(
                                file_rel, "$.ruleset",
                                "规则集 %s samples.%s[%d] 缺少非空 %s（R24 样本须带出处）" % (ruleset_rel, group, idx, key),
                            )

    # ---- factor ----
    def validate_factor(self, file_rel: str, spec: dict, stem: str) -> None:
        for key in spec:
            if key not in FACTOR_ALLOWED:
                self.fail(file_rel, "$." + key, "契约外字段" + ("（因子不按语言分支，R24）" if key in {"lang", "language"} else ""))
        self._check_common_header(file_rel, spec)
        self._require_keys(file_rel, spec, ("schema_version", "kind", "id", "name", "implementation", "function", "inputs", "outputs", "examples"))
        if spec.get("schema_version") != 1:
            self.fail(file_rel, "$.schema_version", "必须为 1")
        if spec.get("id") != stem or not ID_PATTERN.match(str(spec.get("id", ""))):
            self.fail(file_rel, "$.id", "id 必须等于文件名 stem 且匹配 ^[a-z0-9][a-z0-9_-]*$")
        if not isinstance(spec.get("name"), str) or not spec.get("name"):
            self.fail(file_rel, "$.name", "必须是非空字符串")
        impl_rel = spec.get("implementation")
        impl_path = self.check_repo_rel(impl_rel, "$.implementation") if isinstance(impl_rel, str) else None
        if not isinstance(impl_rel, str) or not impl_rel.endswith(".py"):
            self.fail(file_rel, "$.implementation", "必须指向仓库内 .py 文件")
        func_name = spec.get("function")
        if not isinstance(func_name, str) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", func_name):
            self.fail(file_rel, "$.function", "必须是合法 Python 标识符")
        if impl_path is not None and impl_path.is_file():
            try:
                tree = ast.parse(impl_path.read_text(encoding="utf-8"))
            except SyntaxError as exc:
                self.fail(file_rel, "$.implementation", "实现文件语法错误：%s" % exc)
            else:
                defined = any(
                    isinstance(node, ast.FunctionDef) and node.name == func_name and len(node.args.args) >= 1
                    for node in tree.body
                )
                if isinstance(func_name, str) and not defined:
                    self.fail(file_rel, "$.function", "实现文件缺少顶层函数 %s(inputs, params)" % func_name)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            if alias.name.split(".")[0] not in FACTOR_ALLOWED_IMPORTS:
                                self.fail(file_rel, "$.implementation", "因子实现导入了非纯计算模块：" + alias.name)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        if node.module.split(".")[0] not in FACTOR_ALLOWED_IMPORTS:
                            self.fail(file_rel, "$.implementation", "因子实现导入了非纯计算模块：" + node.module)
                    elif isinstance(node, ast.Call):
                        name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                        if name in FACTOR_FORBIDDEN_CALLS:
                            self.fail(file_rel, "$.implementation", "因子实现禁止文件/系统调用：" + name)
                self._check_condition_language_branch(file_rel, tree, "$.implementation")

        inputs = spec.get("inputs")
        input_names = set()
        if not isinstance(inputs, list) or not inputs:
            self.fail(file_rel, "$.inputs", "必须是非空数组")
        else:
            for idx, item in enumerate(inputs):
                ptr = "$.inputs[%d]" % idx
                if not isinstance(item, dict):
                    self.fail(file_rel, ptr, "必须是对象")
                    continue
                for key in item:
                    if key not in {"name", "type", "required"}:
                        self.fail(file_rel, ptr + "." + key, "契约外字段")
                name = item.get("name")
                if not isinstance(name, str) or not name:
                    self.fail(file_rel, ptr + ".name", "必须是非空字符串")
                elif name in input_names:
                    self.fail(file_rel, ptr + ".name", "输入名重复：" + name)
                else:
                    input_names.add(name)
                if item.get("type") not in FACTOR_TYPES:
                    self.fail(file_rel, ptr + ".type", "类型必须在 %s 内" % sorted(FACTOR_TYPES))
                if "required" in item and not isinstance(item["required"], bool):
                    self.fail(file_rel, ptr + ".required", "必须是布尔")

        params = spec.get("params", [])
        param_names = set()
        if not isinstance(params, list):
            self.fail(file_rel, "$.params", "必须是数组")
            params = []
        for idx, item in enumerate(params):
            ptr = "$.params[%d]" % idx
            if not isinstance(item, dict):
                self.fail(file_rel, ptr, "必须是对象")
                continue
            for key in item:
                if key not in {"name", "type", "default", "min", "max"}:
                    self.fail(file_rel, ptr + "." + key, "契约外字段")
            name = item.get("name")
            if not isinstance(name, str) or not name:
                self.fail(file_rel, ptr + ".name", "必须是非空字符串")
            elif name in param_names:
                self.fail(file_rel, ptr + ".name", "参数名重复：" + name)
            else:
                param_names.add(name)
            if item.get("type") not in FACTOR_TYPES:
                self.fail(file_rel, ptr + ".type", "类型必须在 %s 内" % sorted(FACTOR_TYPES))
            if "default" not in item:
                self.fail(file_rel, ptr + ".default", "必须声明默认值（不得在代码里另存第二份）")
            for bound in ("min", "max"):
                if bound in item and (isinstance(item[bound], bool) or not isinstance(item[bound], (int, float))):
                    self.fail(file_rel, ptr + "." + bound, "必须是数字")

        outputs = spec.get("outputs")
        output_names = set()
        if not isinstance(outputs, list) or not outputs:
            self.fail(file_rel, "$.outputs", "必须是非空数组")
        else:
            for idx, item in enumerate(outputs):
                ptr = "$.outputs[%d]" % idx
                if not isinstance(item, dict):
                    self.fail(file_rel, ptr, "必须是对象")
                    continue
                if set(item) != {"name", "type"}:
                    self.fail(file_rel, ptr, "只允许 name 与 type 两键")
                name = item.get("name")
                if not isinstance(name, str) or not name:
                    self.fail(file_rel, ptr + ".name", "必须是非空字符串")
                elif name in output_names:
                    self.fail(file_rel, ptr + ".name", "输出名重复：" + name)
                else:
                    output_names.add(name)
                if item.get("type") not in FACTOR_TYPES:
                    self.fail(file_rel, ptr + ".type", "类型必须在 %s 内" % sorted(FACTOR_TYPES))

        examples = spec.get("examples")
        if not isinstance(examples, list) or not examples:
            self.fail(file_rel, "$.examples", "必须是非空数组（正反例与可复算样例）")
            return
        seen_examples = set()
        for idx, example in enumerate(examples):
            ptr = "$.examples[%d]" % idx
            if not isinstance(example, dict):
                self.fail(file_rel, ptr, "必须是对象")
                continue
            for key in example:
                if key not in {"id", "input", "expect"}:
                    self.fail(file_rel, ptr + "." + key, "契约外字段")
            eid = example.get("id")
            if not isinstance(eid, str) or not eid:
                self.fail(file_rel, ptr + ".id", "必须是非空字符串")
            elif eid in seen_examples:
                self.fail(file_rel, ptr + ".id", "例子 id 重复：" + eid)
            else:
                seen_examples.add(eid)
            payload = example.get("input")
            if not isinstance(payload, dict):
                self.fail(file_rel, ptr + ".input", "必须是 {inputs, params} 对象")
            else:
                for key in payload:
                    if key not in {"inputs", "params"}:
                        self.fail(file_rel, ptr + ".input." + key, "只允许 inputs / params")
                values = payload.get("inputs")
                if not isinstance(values, dict):
                    self.fail(file_rel, ptr + ".input.inputs", "必须是对象")
                else:
                    for key in values:
                        if key not in input_names:
                            self.fail(file_rel, ptr + ".input.inputs", "未声明的输入键：" + str(key))
                    for name in input_names:
                        if name not in values:
                            # 必填输入才强制；未标 required 的输入按可选处理
                            decl = next((x for x in inputs if isinstance(x, dict) and x.get("name") == name), {})
                            if decl.get("required"):
                                self.fail(file_rel, ptr + ".input.inputs", "缺少必填输入：" + name)
                eparams = payload.get("params", {})
                if not isinstance(eparams, dict):
                    self.fail(file_rel, ptr + ".input.params", "必须是对象")
                else:
                    for key in eparams:
                        if key not in param_names:
                            self.fail(file_rel, ptr + ".input.params", "未声明的参数键：" + str(key))
            expect = example.get("expect")
            if not isinstance(expect, dict):
                self.fail(file_rel, ptr + ".expect", "必须是对象")
            elif set(expect) != output_names:
                self.fail(file_rel, ptr + ".expect", "expect 键必须与 outputs 一致：%s" % sorted(output_names))

    # ---- panel ----
    def _check_panel_forbidden(self, file_rel: str, pointer: str, data) -> None:
        if isinstance(data, dict):
            for key, value in data.items():
                if key in PANEL_FORBIDDEN:
                    self.fail(file_rel, pointer + "." + key, "面板不得携带判定线/门槛/取数键（%s）" % key)
                else:
                    self._check_panel_forbidden(file_rel, pointer + "." + key, value)
        elif isinstance(data, list):
            for idx, value in enumerate(data):
                self._check_panel_forbidden(file_rel, "%s[%d]" % (pointer, idx), value)

    def validate_panel(self, file_rel: str, spec: dict, stem: str) -> None:
        for key in spec:
            if key not in PANEL_ALLOWED:
                self.fail(file_rel, "$." + key, "契约外字段")
        self._check_common_header(file_rel, spec)
        self._check_panel_forbidden(file_rel, "$", spec)
        if spec.get("schema_version") != 1:
            self.fail(file_rel, "$.schema_version", "必须为 1")
        if spec.get("id") != stem or not ID_PATTERN.match(str(spec.get("id", ""))):
            self.fail(file_rel, "$.id", "id 必须等于文件名 stem 且匹配 ^[a-z0-9][a-z0-9_-]*$")
        if not isinstance(spec.get("name"), str) or not spec.get("name"):
            self.fail(file_rel, "$.name", "必须是非空字符串")
        if spec.get("surface") not in PANEL_SURFACES:
            self.fail(file_rel, "$.surface", "只允许 %s" % sorted(PANEL_SURFACES))
        sizes = {}
        for key in ("min_w", "min_h", "default_w", "default_h"):
            val = spec.get(key)
            if isinstance(val, bool) or not isinstance(val, int) or val < 1:
                self.fail(file_rel, "$." + key, "必须是 >=1 的正整数")
            else:
                sizes[key] = val
        if len(sizes) == 4:
            if sizes["min_w"] > sizes["default_w"] or sizes["min_h"] > sizes["default_h"]:
                self.fail(file_rel, "$.min_w", "最小尺寸不得大于默认尺寸")
            if sizes["default_w"] > 24:
                self.fail(file_rel, "$.default_w", "默认宽度不得越过 grid.columns 上限 24")
        content = spec.get("content")
        if not isinstance(content, dict):
            self.fail(file_rel, "$.content", "必须是对象")
            return
        for key in content:
            if key not in PANEL_CONTENT_KEYS:
                self.fail(file_rel, "$.content." + str(key), "content 只允许 type / title / text / items")
        ctype = content.get("type")
        if ctype not in {"list", "kv", "text"}:
            self.fail(file_rel, "$.content.type", "只允许 list / kv / text")
            return
        if "title" in content and (not isinstance(content["title"], str) or not content["title"]):
            self.fail(file_rel, "$.content.title", "必须是非空字符串")
        if ctype == "text":
            if not isinstance(content.get("text"), str) or not content.get("text"):
                self.fail(file_rel, "$.content.text", "text 类型必须提供非空 text")
            if "items" in content:
                self.fail(file_rel, "$.content.items", "text 类型不得带 items")
            return
        items = content.get("items")
        if not isinstance(items, list) or not items:
            self.fail(file_rel, "$.content.items", "必须是非空数组")
            return
        allowed_keys = PANEL_ITEM_KEYS[ctype]
        for idx, item in enumerate(items):
            ptr = "$.content.items[%d]" % idx
            if not isinstance(item, dict):
                self.fail(file_rel, ptr, "必须是对象")
                continue
            if set(item) != allowed_keys:
                self.fail(file_rel, ptr, "只允许键 %s" % sorted(allowed_keys))
            for key, val in item.items():
                if key in allowed_keys and (not isinstance(val, str) or not val):
                    self.fail(file_rel, ptr + "." + key, "必须是非空字符串")
        if "text" in content:
            self.fail(file_rel, "$.content.text", "%s 类型不得带 text" % ctype)

    # ---- ai_operator ----
    def _scan_operator_script(self, file_rel: str, script_rel: str) -> None:
        script_path = self.check_repo_rel(script_rel, "$.command")
        if script_path is None:
            return
        try:
            tree = ast.parse(script_path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            self.fail(file_rel, "$.command", "适配器脚本语法错误：%s" % exc)
            return
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in OPERATOR_FORBIDDEN_IMPORTS:
                        self.fail(file_rel, "$.command", "只读适配器禁止导入网络/子进程/写文件模块：" + alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] in OPERATOR_FORBIDDEN_IMPORTS:
                    self.fail(file_rel, "$.command", "只读适配器禁止导入网络/子进程/写文件模块：" + node.module)
            elif isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                if name in OPERATOR_FORBIDDEN_CALLS:
                    self.fail(file_rel, "$.command", "只读适配器禁止写/系统调用：" + name)
                if name == "open":
                    mode = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else ""
                    if isinstance(mode, str) and any(ch in mode for ch in "wax+"):
                        self.fail(file_rel, "$.command", "只读适配器禁止以写模式 open：" + mode)
        self._check_condition_language_branch(file_rel, tree, "$.command")

    def validate_operator(self, file_rel: str, spec: dict, stem: str) -> None:
        for key in spec:
            if key not in OPERATOR_ALLOWED:
                self.fail(file_rel, "$." + key, "契约外字段")
        self._check_common_header(file_rel, spec)
        if spec.get("schema_version") != 1:
            self.fail(file_rel, "$.schema_version", "必须为 1")
        if spec.get("id") != stem or not ID_PATTERN.match(str(spec.get("id", ""))):
            self.fail(file_rel, "$.id", "id 必须等于文件名 stem 且匹配 ^[a-z0-9][a-z0-9_-]*$")
        if not isinstance(spec.get("name"), str) or not spec.get("name"):
            self.fail(file_rel, "$.name", "必须是非空字符串")
        if spec.get("transport") != "stdio_command":
            self.fail(file_rel, "$.transport", "v1 只允许 stdio_command")
        command = spec.get("command")
        if not isinstance(command, list) or not command or not all(isinstance(x, str) and x for x in command):
            self.fail(file_rel, "$.command", "必须是非空字符串数组")
        else:
            for idx, token in enumerate(command):
                ptr = "$.command[%d]" % idx
                if token in OPERATOR_PLACEHOLDERS:
                    continue
                if token.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", token) or ".." in Path(token).parts:
                    self.fail(file_rel, ptr, "不允许绝对路径或 '..'（换机可用；用 {python}/{repo} 占位符）")
                    continue
                if "/" in token or "\\" in token or token.endswith(".py"):
                    if not (ROOT / token).is_file():
                        self.fail(file_rel, ptr, "command 指向的文件不存在：" + token)
                    elif token.endswith(".py"):
                        self._scan_operator_script(file_rel, token)
        perms = spec.get("permissions")
        if not isinstance(perms, dict):
            self.fail(file_rel, "$.permissions", "必须是对象")
        else:
            for key in perms:
                if key not in {"read_only", "write", "network", "paths"}:
                    self.fail(file_rel, "$.permissions." + str(key), "契约外权限键")
            if perms.get("read_only") is not True:
                self.fail(file_rel, "$.permissions.read_only", "必须为 true（v1 只接受只读操作员）")
            if perms.get("write") is not False:
                self.fail(file_rel, "$.permissions.write", "必须为 false（写权限不属于只读契约）")
            if perms.get("network") is not False:
                self.fail(file_rel, "$.permissions.network", "必须为 false（v1 不允许网络）")
            paths = perms.get("paths")
            if not isinstance(paths, list) or not paths or not all(isinstance(x, str) and x for x in paths):
                self.fail(file_rel, "$.permissions.paths", "必须是非空仓库相对路径数组")
            else:
                for idx, relpath in enumerate(paths):
                    if self.check_repo_rel(relpath, "$.permissions.paths[%d]" % idx) is None:
                        continue
        timeout = spec.get("timeout_s")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0 or timeout > 300:
            self.fail(file_rel, "$.timeout_s", "必须是 (0, 300] 内的数字")
        in_contract = spec.get("input_contract")
        if not isinstance(in_contract, dict) or not isinstance(in_contract.get("required"), list):
            self.fail(file_rel, "$.input_contract.required", "必须是数组")
        else:
            required = in_contract["required"]
            if not all(isinstance(x, str) and x for x in required):
                self.fail(file_rel, "$.input_contract.required", "只能包含非空字符串")
            else:
                if not OPERATOR_REQUIRED_TASK.issubset(set(required)):
                    self.fail(file_rel, "$.input_contract.required", "必须包含 task_id/op/path/read_only")
                if not set(required).issubset(OPERATOR_ALLOWED_TASK):
                    self.fail(file_rel, "$.input_contract.required", "含契约外字段")
        out_contract = spec.get("output_contract")
        if not isinstance(out_contract, dict):
            self.fail(file_rel, "$.output_contract", "必须是对象")
        else:
            succ = out_contract.get("success_required")
            err = out_contract.get("error_required")
            if not isinstance(succ, list) or not {"ok", "result"}.issubset(set(succ)):
                self.fail(file_rel, "$.output_contract.success_required", "必须包含 ok 与 result")
            if not isinstance(err, list) or not {"ok", "error_code", "message"}.issubset(set(err)):
                self.fail(file_rel, "$.output_contract.error_required", "必须包含 ok/error_code/message")
            for key in out_contract:
                if key not in {"success_required", "error_required"}:
                    self.fail(file_rel, "$.output_contract." + str(key), "契约外字段")
        policy = spec.get("failure_policy")
        if not isinstance(policy, dict):
            self.fail(file_rel, "$.failure_policy", "必须是对象")
        else:
            for key, allowed in OPERATOR_FAILURE_POLICY.items():
                if policy.get(key) not in allowed:
                    self.fail(file_rel, "$.failure_policy." + key, "只允许取值 %s" % sorted(allowed))
            for key in policy:
                if key not in OPERATOR_FAILURE_POLICY:
                    self.fail(file_rel, "$.failure_policy." + str(key), "契约外字段")

    # ---- plugin file ----
    def validate_plugin_file(self, path: Path) -> None:
        file_rel = rel(path)
        if not path.is_file():
            self.load_errors.append((file_rel, "文件不存在"))
            return
        try:
            spec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self.load_errors.append((file_rel, "JSON 读取失败：%s" % exc))
            return
        if not isinstance(spec, dict):
            self.fail(file_rel, "$", "顶层必须是 JSON 对象")
            return
        kind = spec.get("kind")
        if kind not in KINDS:
            self.fail(file_rel, "$.kind", "未知插件 kind=%r（必须属于 %s）" % (kind, sorted(KINDS)))
            return
        stem = path.stem
        if kind == "judge":
            self.validate_judge(file_rel, spec, stem)
        elif kind == "factor":
            self.validate_factor(file_rel, spec, stem)
        elif kind == "panel":
            self.validate_panel(file_rel, spec, stem)
        elif kind == "ai_operator":
            self.validate_operator(file_rel, spec, stem)
        if not any(f[0] == file_rel for f in self.failures):
            print("[OK] %s (%s)" % (file_rel, kind))

    def validate_r24_host(self) -> None:
        if not PLUGIN_HOST_PY.is_file():
            self.load_errors.append((rel(PLUGIN_HOST_PY), "通用宿主不存在"))
            return
        try:
            tree = ast.parse(PLUGIN_HOST_PY.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            self.fail(rel(PLUGIN_HOST_PY), "$", "语法错误：%s" % exc)
            return
        self._check_condition_language_branch(rel(PLUGIN_HOST_PY), tree, "$")

    def report(self) -> int:
        for path, reason in self.load_errors:
            print("[FAIL] %s :: $ :: %s" % (path, reason))
        for file_rel, pointer, reason in self.failures:
            print("[FAIL] %s :: %s :: %s" % (file_rel, pointer, reason))
        if self.load_errors:
            return 2
        if self.failures:
            return 1
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="C3 清单外品类插件契约校验器")
    parser.add_argument("--plugin", action="append", help="只校验指定插件声明（可重复）")
    args = parser.parse_args(argv)
    validator = Validator()
    validator.validate_r24_host()
    paths = [Path(p) for p in args.plugin] if args.plugin else sorted(PLUGINS_DIR.glob("*.json"))
    if not paths:
        validator.load_errors.append((rel(PLUGINS_DIR), "未找到任何插件声明"))
    for path in paths:
        validator.validate_plugin_file(path if path.is_absolute() else (ROOT / path))
    code = validator.report()
    if code == 0:
        print("contracts ok: %d plugin declaration(s), R24 host check ok" % len(paths))
    return code


if __name__ == "__main__":
    sys.exit(main())
